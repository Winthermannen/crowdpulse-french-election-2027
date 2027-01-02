"""Public attention: who was looked up on French Wikipedia much more than in a usual week."""

import dataclasses
import json
import logging
import urllib.error
import urllib.request
from datetime import UTC, date, datetime, timedelta
from io import BytesIO
from urllib.parse import unquote

import pytest
from fake_providers import TRACKED

from fetchers.attention import CONTACT, PACE, Attention, Flagged, fetch_attention
from fetchers.http import USER_AGENT

NOW = datetime(2027, 1, 2, 6, 17, tzinfo=UTC)
LAST_DAY = date(2027, 1, 1)  # the latest day that the service has, the day before
BASE = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/fr.wikipedia/all-access/user/"
)


def weeks(last, *before, end=LAST_DAY):
    """Daily views for a last week of `last` views in all, and the weeks before it, newest first.

    Every week's views are spread over its 7 days, so `weeks(300, 100, ...)` has 300 views in the
    last 7 days and 100 in the week before that.
    """
    views = {}
    for number, total in enumerate((last, *before)):
        for day in range(7):
            views[end - timedelta(days=7 * number + day)] = total / 7
    return views


def served(views):
    return {
        "items": [
            {
                "project": "fr.wikipedia",
                "article": "x",
                "granularity": "daily",
                "timestamp": f"{day:%Y%m%d}00",
                "access": "all-access",
                "agent": "user",
                "views": round(count),
            }
            for day, count in sorted(views.items())
        ]
    }


class Wikipedia:
    """A `get` that serves one series for each article, a usual one unless told otherwise."""

    def __init__(self, usual=weeks(700, *[700] * 8), **by_article):
        self.usual, self.by_article, self.asked = usual, by_article, []

    def __call__(self, url):
        self.asked.append(url)
        article = unquote(url.removeprefix(BASE).split("/")[0])
        answer = self.by_article.get(article, self.usual)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(served(answer)).encode()


def read(get, candidates=TRACKED, now=NOW):
    sleeps = []
    return fetch_attention(now, get, candidates, sleep=sleeps.append), sleeps


def test_nobody_is_flagged_in_a_usual_week():
    attention, _ = read(Wikipedia())

    assert attention == Attention()


def test_a_page_read_at_least_twice_as_much_as_in_its_usual_week_is_flagged():
    get = Wikipedia(Bruno_Retailleau=weeks(1400, *[700] * 8))

    attention, _ = read(get)

    assert attention == Attention(flagged=(Flagged("Bruno Retailleau", 2.0),))


def test_a_page_just_under_twice_its_usual_week_is_not_flagged():
    attention, _ = read(Wikipedia(Bruno_Retailleau=weeks(1393, *[700] * 8)))

    assert attention.flagged == ()


def test_a_rise_is_reported_as_how_many_times_the_usual_week_and_rounded():
    get = Wikipedia(
        Bruno_Retailleau=weeks(14_000, *[700] * 8),  # 20 times
        Gabriel_Attal=weeks(2_310, *[700] * 8),  # 3.3 times
    )

    attention, _ = read(get)

    assert attention.flagged == (Flagged("Gabriel Attal", 3.3), Flagged("Bruno Retailleau", 20.0))


def test_the_usual_week_is_the_median_of_the_eight_before_and_one_huge_week_does_not_move_it():
    before = [700, 700, 50_000, 700, 700, 700, 700, 700]
    get = Wikipedia(Gabriel_Attal=weeks(1400, *before))

    attention, _ = read(get)

    assert [f.name for f in attention.flagged] == ["Gabriel Attal"]


def test_a_fall_is_never_reported():
    attention, _ = read(Wikipedia(David_Lisnard=weeks(70, *[7000] * 8)))

    assert attention == Attention()


def test_what_is_kept_holds_no_view_counts():
    get = Wikipedia(Bruno_Retailleau=weeks(14_000, *[700] * 8))

    attention, _ = read(get)

    assert {field.name for field in dataclasses.fields(Attention)} == {"flagged", "unread"}
    assert {field.name for field in dataclasses.fields(Flagged)} == {"name", "times"}
    assert "14000" not in repr(attention) and "700" not in repr(attention)


def test_the_window_ends_at_the_latest_day_the_service_has():
    """Three days behind, the last 7 days are the 7 days that end there."""
    end = LAST_DAY - timedelta(days=3)
    get = Wikipedia(
        usual=weeks(700, *[700] * 8, end=end),
        Bruno_Retailleau=weeks(1400, *[700] * 8, end=end),
    )

    attention, _ = read(get)

    assert [f.name for f in attention.flagged] == ["Bruno Retailleau"]


def test_a_day_that_is_missing_counts_as_no_views():
    views = weeks(1400, *[700] * 8)
    del views[LAST_DAY - timedelta(days=3)]  # one of the last week's days: 1,200 views are left
    get = Wikipedia(usual=weeks(700, *[700] * 8), Bruno_Retailleau=views)

    attention, _ = read(get)

    assert attention.flagged == ()


def test_a_page_with_no_usual_week_to_compare_is_not_flagged():
    attention, _ = read(Wikipedia(Bruno_Retailleau=weeks(5000)))

    assert attention == Attention()


def test_one_request_for_each_named_candidate_spaced_out_and_none_for_other():
    get = Wikipedia()

    _, sleeps = read(get)

    assert len(get.asked) == len(TRACKED) - 1
    assert not any("Other" in url for url in get.asked)
    assert sleeps == [PACE] * (len(get.asked) - 1)
    assert PACE >= 6  # the service allows 10 requests a minute to a client without contact details


def test_an_article_name_is_the_candidates_name_in_french_and_percent_encoded():
    get = Wikipedia()

    read(get)

    assert f"{BASE}Rapha%C3%ABl_Glucksmann/daily/" in " ".join(get.asked)
    assert f"{BASE}Jean-Luc_M%C3%A9lenchon/daily/" in " ".join(get.asked)
    assert f"{BASE}Dominique_de_Villepin/daily/" in " ".join(get.asked)


def test_the_window_asked_for_covers_the_last_week_and_the_eight_before_it_and_the_lag():
    get = Wikipedia()

    read(get)

    *_, start, end = get.asked[0].split("/")
    assert end == "20270101"  # yesterday, the latest day that there can be
    assert date.fromisoformat(f"{start[:4]}-{start[4:6]}-{start[6:]}") <= LAST_DAY - timedelta(
        days=63 + 3 - 1
    )


def test_one_page_that_cannot_be_read_is_named_and_the_others_still_count(caplog):
    get = Wikipedia(
        Gabriel_Attal=urllib.error.HTTPError("https://x", 429, "Too Many Requests", {}, None),
        Bruno_Retailleau=weeks(14_000, *[700] * 8),
    )

    attention, _ = read(get)

    assert attention.unread == ("Gabriel Attal",)
    assert [f.name for f in attention.flagged] == ["Bruno Retailleau"]
    assert "Gabriel Attal" in caplog.text


@pytest.mark.parametrize(
    "broken",
    [
        OSError("down"),
        b"<html>",
        b'{"items": "none"}',
        b'{"items": [{"timestamp": "2027010100"}]}',
        b'{"items": [{"timestamp": "soon", "views": 3}]}',
        b'{"items": []}',
    ],
    ids=["down", "not json", "no list", "no views", "no date", "empty"],
)
def test_when_nothing_can_be_read_the_day_goes_on_and_says_so(broken, caplog):
    caplog.set_level(logging.WARNING)

    attention, _ = read(Wikipedia(usual=broken))

    assert attention.flagged == ()
    assert attention.unread == tuple(name for name in TRACKED if name != "Other")
    assert caplog.records


def test_no_candidates_means_nothing_to_read_and_nothing_asked():
    get = Wikipedia()

    attention, sleeps = read(get, candidates=["Other"])

    assert attention == Attention()
    assert get.asked == [] and sleeps == []


# --- The one network call that the module makes itself ---


@pytest.fixture
def sent(monkeypatch):
    requests = []

    def urlopen(request, timeout):
        requests.append(request)
        return BytesIO(b"{}")

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return requests


def test_by_default_the_service_gets_the_generic_client_name_and_no_contact_details(
    sent, monkeypatch
):
    monkeypatch.delenv(CONTACT, raising=False)

    fetch_attention(NOW, candidates=["Gabriel Attal"], sleep=lambda seconds: None)

    assert [r.get_header("User-agent") for r in sent] == [USER_AGENT]


def test_an_optional_setting_adds_contact_details_to_the_client_name(sent, monkeypatch):
    monkeypatch.setenv(CONTACT, "  crowdpulse@example.org ")

    fetch_attention(NOW, candidates=["Gabriel Attal"], sleep=lambda seconds: None)

    assert [r.get_header("User-agent") for r in sent] == [f"{USER_AGENT} (crowdpulse@example.org)"]


def test_the_service_is_never_asked_for_anything_but_wikimedia_pageviews(sent, monkeypatch):
    monkeypatch.delenv(CONTACT, raising=False)

    fetch_attention(NOW, candidates=TRACKED, sleep=lambda seconds: None)

    assert {r.full_url.split("/per-article/")[0] for r in sent} == {
        "https://wikimedia.org/api/rest_v1/metrics/pageviews"
    }


@pytest.mark.live
def test_live_page_views_are_readable():
    attention = fetch_attention(datetime.now(UTC), candidates=["Raphaël Glucksmann"])

    assert attention.unread == ()
