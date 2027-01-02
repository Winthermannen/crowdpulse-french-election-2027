"""The poll and the election facts that the jurors read. SPEC.md, "Evidence source"."""

import copy
import json
import logging
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

import pytest
from fake_providers import recorded_evidence

from fetchers.evidence import EvidenceError, could_anchor
from fetchers.repere import MAX_POLLSTERS
from fetchers.http import USER_AGENT, get_bytes
from fetchers.polls import fetch_evidence
from fetchers.repere import DATASET_URL, ROWS_URL, read_repere
from fetchers.wikipedia_polls import PAGE_URL, read_wikipedia
from jury.prompt import FIRST_ROUND, SECOND_ROUND

FIXTURES = Path(__file__).parent / "fixtures/evidence"
NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)


class Network:
    """A `get` that serves the recorded answers, and remembers what was asked for."""

    def __init__(self):
        self.served = recorded_evidence()
        self.asked = []

    def __call__(self, url):
        self.asked.append(url)
        answer = self.served[url]
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, bytes) else json.dumps(answer).encode()

    def file(self, name):
        """The address of one of the dataset's files, as the tabular API serves it."""
        [resource] = [r for r in self.served[DATASET_URL]["resources"] if r["title"] == name]
        return ROWS_URL.format(id=resource["id"])


@pytest.fixture
def network():
    return Network()


def test_the_reference_poll_is_read_with_its_pollster_and_date(network):
    evidence = fetch_evidence(NOW, network)

    poll = evidence.poll
    assert (poll.pollster, poll.sponsor) == ("Toluna Harris Interactive", "M6, RTL et L'Express")
    assert poll.published == date(2026, 12, 20)
    assert (poll.fieldwork, poll.sample) == ("15-17 décembre 2026", "2 059 inscrits")
    assert poll.link.startswith("https://www.commission-des-sondages.fr/")
    assert [(score.name, score.percent) for score in poll.scores[:4]] == [
        ("Marine Le Pen", 31.0),
        ("Jean-Luc Mélenchon", 19.0),
        ("David Lisnard", 17.0),
        ("Raphaël Glucksmann", 10.0),
    ]
    assert evidence.source.startswith("Repère 2027")
    assert evidence.link.startswith("https://www.data.gouv.fr/datasets/")


def test_the_run_off_polls_keep_their_own_pollster_and_date(network):
    evidence = fetch_evidence(NOW, network)

    [lisnard, melenchon] = evidence.duels
    assert (lisnard.a.name, lisnard.a.percent) == ("M. Le Pen", 50.0)
    assert (lisnard.b.name, lisnard.b.percent) == ("D. Lisnard", 50.0)
    assert melenchon.b.percent == 34.0
    assert lisnard.pollster == "Toluna Harris Interactive"
    assert lisnard.published == date(2026, 12, 20)


def test_who_is_running_comes_with_each_persons_status(network):
    evidence = fetch_evidence(NOW, network)

    status = {candidacy.name: candidacy.status for candidacy in evidence.candidacies}
    assert status["Marine Le Pen"] == "declared"
    assert status["David Lisnard"] == "declared"
    assert status["Jordan Bardella"] == "likely"
    assert status["François Hollande"] == "likely"
    assert status["François Ruffin"] == "withdrawn"
    assert evidence.checked == date(2026, 12, 25)


def test_the_calendar_holds_what_is_to_come_and_the_last_30_days(network):
    evidence = fetch_evidence(NOW, network)

    titles = {event.title: event for event in evidence.events}
    assert titles["PREMIER TOUR"].day == date(2027, 4, 11)
    assert titles["SECOND TOUR"].day == date(2027, 4, 25)
    assert titles["Clôture des parrainages"].upcoming
    assert not titles["Les dates de l'élection sont avancées d'une semaine"].upcoming
    # Older events are history, and the juror's own knowledge covers them.
    assert "Convention de La France insoumise au Bourget" not in titles
    assert all(
        event.upcoming or NOW.date() - timedelta(days=30) <= event.day for event in evidence.events
    )
    days = [event.day for event in evidence.events if event.day]
    assert days == sorted(days)


def test_the_election_dates_in_the_prompt_are_the_ones_in_the_calendar(network):
    events = {event.title: event.day for event in fetch_evidence(NOW, network).events}

    assert (events["PREMIER TOUR"], events["SECOND TOUR"]) == (FIRST_ROUND, SECOND_ROUND)


def test_a_long_description_is_cut(network):
    rows = network.served[network.file("calendrier-presidentielle-2027.csv")]["data"]
    rows[0]["description"] = "mot " * 200

    descriptions = [event.description for event in fetch_evidence(NOW, network).events]

    assert max(map(len, descriptions)) <= 240


def test_only_the_tabular_api_and_the_dataset_listing_are_read(network):
    fetch_evidence(NOW, network)

    assert network.asked[0] == DATASET_URL
    assert all(
        url.startswith("https://tabular-api.data.gouv.fr/api/resources/")
        for url in network.asked[1:]
    )
    # The files' own address and the redirecting "latest file" address are closed to programs.
    assert not any("static.data.gouv.fr" in url or "/datasets/r/" in url for url in network.asked)
    assert PAGE_URL not in network.asked, "Wikipedia is only a fallback"


def test_a_file_with_more_than_one_page_is_read_to_the_end(network):
    url = network.file("duels-second-tour.csv")
    first = copy.deepcopy(network.served[url])
    second = copy.deepcopy(first)
    first["data"] = first["data"][:1]
    first["links"]["next"] = url + "&page=2"
    second["data"] = second["data"][1:]
    network.served[url], network.served[url + "&page=2"] = first, second

    assert len(fetch_evidence(NOW, network).duels) == 2


def test_a_next_page_on_another_host_is_not_followed(network):
    url = network.file("duels-second-tour.csv")
    page = network.served[url]
    page["links"]["next"] = "https://elsewhere.example/rows"

    evidence = fetch_evidence(NOW, network)

    assert "https://elsewhere.example/rows" not in network.asked
    assert evidence.source.startswith("the list of polls on French Wikipedia")


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda n: n.served.update({DATASET_URL: OSError("down")}), id="down"),
        pytest.param(lambda n: n.served.update({DATASET_URL: b"<html>"}), id="not json"),
        pytest.param(
            lambda n: n.served[DATASET_URL].update(license="cc-by-nc"), id="another licence"
        ),
        pytest.param(
            lambda n: n.served[DATASET_URL].update(
                resources=[
                    r
                    for r in n.served[DATASET_URL]["resources"]
                    if r["title"] != "duels-second-tour.csv"
                ]
            ),
            id="a file is gone",
        ),
        pytest.param(
            lambda n: n.served[n.file("intentions-vote-vague-reference.csv")].update(data=[]),
            id="no scores",
        ),
        pytest.param(
            lambda n: n.served[n.file("intentions-vote-vague-reference.csv")]["data"][0].update(
                date_publication_iso="2027-02-01"
            ),
            id="a poll from the future",
        ),
        pytest.param(
            lambda n: n.served[n.file("intentions-vote-vague-reference.csv")]["data"][0].update(
                intentions_vote_pct=3100
            ),
            id="a score above 100",
        ),
        pytest.param(
            lambda n: n.served[n.file("intentions-vote-vague-reference.csv")]["data"][0].pop(
                "candidat"
            ),
            id="a field is gone",
        ),
    ],
)
def test_a_dataset_that_cannot_be_used_falls_back_to_wikipedia(network, damage, caplog):
    damage(network)

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("the list of polls on French Wikipedia")
    assert "French Wikipedia" in caplog.text


def test_the_fallback_gives_the_latest_poll_alone_with_its_fieldwork_end(network):
    network.served[DATASET_URL] = OSError("down")

    evidence = fetch_evidence(NOW, network)

    poll = evidence.poll
    assert (poll.pollster, poll.sponsor) == ("Harris", "M6, RTL et L'Express")
    assert poll.published == date(2026, 12, 17)  # the page gives no publication date
    assert (poll.fieldwork, poll.sample) == ("15-17 décembre 2026", "2 059")
    assert [(s.name, s.percent) for s in poll.scores[:3]] == [
        ("Le Pen", 31.0),
        ("Mélenchon", 19.0),
        ("Lisnard", 17.0),
    ]
    assert poll.link.startswith("https://www.commission-des-sondages.fr/")
    assert (evidence.duels, evidence.candidacies, evidence.events) == ((), (), ())
    assert evidence.checked is None


def test_the_fallback_reads_the_normal_page_and_never_the_api(network):
    network.served[DATASET_URL] = OSError("down")

    fetch_evidence(NOW, network)

    assert PAGE_URL in network.asked
    assert not any("/w/" in url or "api.php" in url for url in network.asked)
    assert PAGE_URL.startswith("https://fr.wikipedia.org/wiki/")


def test_the_fallback_reads_a_decimal_comma_and_ignores_columns_without_a_score():
    page = (FIXTURES / "wikipedia.html").read_text(encoding="utf-8")
    second = page.index("14-16 décembre")
    assert "11,5" in page[second:], "the recorded page has a decimal score"
    served = {PAGE_URL: page.replace("15-17 décembre", "14-16 décembre").encode()}

    poll = read_wikipedia(NOW, served.__getitem__).poll

    assert poll.published == date(2026, 12, 16)
    assert all(score.name not in ("", "Autres") for score in poll.scores)


@pytest.mark.parametrize(
    ("written", "day"),
    [
        ("15-17 décembre", date(2026, 12, 17)),
        ("28 nov.-1er déc.", date(2026, 12, 1)),
        ("4 janv.", date(2026, 1, 4)),
        ("30 août-2 sept.", date(2026, 9, 2)),
    ],
)
def test_the_fallback_dates_a_poll_by_the_end_of_its_fieldwork(written, day):
    page = (FIXTURES / "wikipedia.html").read_text(encoding="utf-8")
    served = {PAGE_URL: page.replace("15-17 décembre", written).encode()}

    assert (
        read_wikipedia(datetime(2026, 12, 31, tzinfo=UTC), served.__getitem__).poll.published == day
    )


def test_the_fallback_uses_the_previous_year_before_the_new_one_has_a_table():
    served = {PAGE_URL: (FIXTURES / "wikipedia.html").read_bytes()}

    poll = read_wikipedia(datetime(2027, 1, 3, tzinfo=UTC), served.__getitem__).poll

    assert poll.published == date(2026, 12, 17)


def test_both_sources_failing_is_an_error_that_names_both(network):
    network.served[DATASET_URL] = OSError("the dataset is down")
    network.served[PAGE_URL] = HTTPError(PAGE_URL, 503, "Unavailable", {}, None)

    with pytest.raises(EvidenceError) as error:
        fetch_evidence(NOW, network)

    assert "the dataset is down" in str(error.value)
    assert "503" in str(error.value)


def test_a_page_without_a_usable_table_is_an_error():
    served = {
        PAGE_URL: b"<html><body><h3 id='Ann\xc3\xa9e_2026'></h3><p>No table.</p></body></html>"
    }

    with pytest.raises(EvidenceError):
        read_wikipedia(NOW, served.__getitem__)


def test_the_betting_filter_runs_on_the_poll_text(network, caplog):
    rows = network.served[network.file("intentions-vote-vague-reference.csv")]["data"]
    for row in rows:
        row["commanditaire"] = "Polymarket"

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("the list of polls on French Wikipedia")
    assert "betting" in caplog.text


@pytest.mark.parametrize(
    "wording",
    [
        "Cotes de Polymarket pour Lisnard",
        "Les parieurs misent sur Le Pen",
        "DeepSeek prédit le vainqueur",
    ],
)
def test_a_calendar_event_that_could_anchor_a_juror_is_left_out_alone(network, wording, caplog):
    caplog.set_level(logging.WARNING)
    rows = network.served[network.file("calendrier-presidentielle-2027.csv")]["data"]
    rows[0]["description"] = wording

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("Repère 2027")
    assert rows[0]["evenement"] not in {event.title for event in evidence.events}
    assert len(evidence.events) == 20
    assert not could_anchor(evidence)


def test_the_wikipedia_fallback_runs_the_betting_filter_too(network):
    network.served[DATASET_URL] = OSError("down")
    network.served[PAGE_URL] = network.served[PAGE_URL].replace(b">M6<", b">Polymarket<")

    with pytest.raises(EvidenceError, match="betting"):
        fetch_evidence(NOW, network)


def test_no_juror_name_reaches_the_evidence(network):
    rows = network.served[network.file("intentions-vote-vague-reference.csv")]["data"]
    rows[0]["institut"] = "Gemini"

    assert fetch_evidence(NOW, network).source.startswith("the list of polls")


@pytest.mark.live
def test_live_evidence_is_readable():
    evidence = read_repere(datetime.now(UTC))

    assert evidence.poll.scores
    assert evidence.candidacies
    days = {event.title: event.day for event in evidence.events}
    # The prompt names these dates: if the calendar moves them, the prompt needs a new version.
    assert (days["PREMIER TOUR"], days["SECOND TOUR"]) == (FIRST_ROUND, SECOND_ROUND)


@pytest.mark.live
def test_live_poll_sources_still_allow_reading():
    """The automatic part of the rule in SPEC.md, "Which sources may be read"."""
    for url in (DATASET_URL, ROWS_URL.format(id="x"), PAGE_URL):
        root = "/".join(url.split("/")[:3])
        robots = RobotFileParser()
        try:
            robots.parse(get_bytes(f"{root}/robots.txt").decode("utf-8", "replace").splitlines())
        except HTTPError as error:
            assert error.code == 404, f"{root}/robots.txt refused"
            robots.parse([])
        for reader in (USER_AGENT, "Claude-User", "ChatGPT-User"):
            assert robots.can_fetch(reader, url), f"{reader} may not read {url}"


# --- The panel: the latest poll of each pollster ---

POLLS = "sondages-presidentielle-2027.csv"
HEAD = "Terrain 1-2 décembre, en ligne · hypothèse unique, six noms : "
SIX = "Le Pen 30 · Mélenchon 20 · Lisnard 18 · Glucksmann 12 · Philippe 8 · Attal 5 (total 93)"


def poll_row(pollster="Ifop-Fiducial", day="2026-12-20", text=HEAD + SIX, sponsor="LCI", **more):
    return {
        "date_publication_iso": day,
        "institut": pollster,
        "commanditaire": sponsor,
        "principaux_enseignements": text,
        "url_source": f"https://www.commission-des-sondages.fr/notice-{pollster}-{day}.pdf",
    } | more


def serve_polls(network, *rows):
    network.served[network.file(POLLS)] = {"data": list(rows), "links": {"next": None}}


def panel(network, now=NOW):
    return fetch_evidence(now, network).panel


def test_the_panel_holds_each_pollsters_latest_poll_of_the_last_30_days(network):
    found = panel(network)

    # Harris, YouGov, Ifop, OpinionWay, Elabe, Odoxa and Ipsos: the polls of 1 December or later,
    # and Cluster17's of 30 November is too old. Each pollster appears once, newest first.
    assert [(p.pollster, p.published) for p in found] == [
        ("Toluna Harris Interactive", date(2026, 12, 20)),
        ("YouGov", date(2026, 12, 17)),
        ("Ifop-Fiducial", date(2026, 12, 16)),
        ("OpinionWay", date(2026, 12, 15)),
        ("Elabe", date(2026, 12, 12)),
        ("Odoxa", date(2026, 12, 8)),
        ("Ipsos bva", date(2026, 12, 6)),
    ]


def test_a_pollsters_first_hypothesis_is_read_with_its_decimal_commas(network):
    ifop = next(p for p in panel(network) if p.pollster == "Ifop-Fiducial")

    assert ifop.sponsor == "LCI, Le Figaro et Sud Radio"
    assert ifop.link.startswith("https://www.commission-des-sondages.fr/")
    assert [(s.name, s.percent) for s in ifop.scores[:4]] == [
        ("Le Pen", 31.5),
        ("Mélenchon", 19.0),
        ("Lisnard", 17.0),
        ("Glucksmann", 11.5),
    ]
    assert len(ifop.scores) == 14
    assert sum(score.percent for score in ifop.scores) == 100


def test_a_poll_that_leaves_its_first_hypothesis_out_gives_the_first_it_reports(network):
    yougov = next(p for p in panel(network) if p.pollster == "YouGov")

    # Its text says that hypothesis 1 adds up to 101, and reports hypotheses 2 and 3 only.
    assert [(s.name, s.percent) for s in yougov.scores[:3]] == [
        ("Le Pen", 34.0),
        ("Lisnard", 18.0),
        ("Mélenchon", 15.0),
    ]
    assert sum(score.percent for score in yougov.scores) == 100
    assert "Philippe" not in {score.name for score in yougov.scores}


def test_the_run_offs_are_read_in_the_order_the_pollster_gives_them(network):
    ifop = next(p for p in panel(network) if p.pollster == "Ifop-Fiducial")
    odoxa = next(p for p in panel(network) if p.pollster == "Odoxa")

    assert [(d.a.name, d.a.percent, d.b.name, d.b.percent) for d in ifop.duels] == [
        ("Le Pen", 51.0, "Lisnard", 49.0),
        ("Le Pen", 55.0, "Glucksmann", 45.0),
        ("Le Pen", 57.0, "Philippe", 43.0),
        ("Le Pen", 66.0, "Mélenchon", 34.0),
    ]
    assert (odoxa.duels[0].a.name, odoxa.duels[0].b.name) == ("Lisnard", "Le Pen")
    assert next(p for p in panel(network) if p.pollster == "Ipsos bva").duels == ()


def test_a_poll_with_a_bad_run_off_keeps_its_first_round_and_its_good_run_offs(network, caplog):
    duels = "Le Pen 53 / Lisnard 47, Le Pen 70 / Philippe 40, Le Pen 60 / Attal 40"
    text = HEAD + SIX + " · trois duels : " + duels
    serve_polls(network, poll_row(text=text))

    [poll] = panel(network)

    assert [(d.b.name) for d in poll.duels] == ["Lisnard", "Attal"]
    assert "Philippe" in caplog.text


def test_the_panel_is_at_most_eight_pollsters(network):
    serve_polls(network, *(poll_row(f"Pollster {n}", f"2026-12-{20 - n:02}") for n in range(10)))

    found = panel(network)

    assert MAX_POLLSTERS == 8
    assert [p.pollster for p in found] == [f"Pollster {n}" for n in range(8)]


def test_a_pollster_is_one_pollster_whatever_its_capitals_or_spaces(network):
    serve_polls(
        network,
        poll_row("Ifop-Fiducial", "2026-12-20"),
        poll_row(" IFOP-fiducial ", "2026-12-24"),
    )

    assert [p.published for p in panel(network)] == [date(2026, 12, 24)]


def test_the_latest_poll_of_a_pollster_is_the_latest_by_date_and_not_by_position(network):
    serve_polls(
        network,
        poll_row("Elabe", "2026-12-10"),
        poll_row("Elabe", "2026-12-18"),
        poll_row("Elabe", "2026-12-12"),
    )

    assert [p.published for p in panel(network)] == [date(2026, 12, 18)]


def test_polls_older_than_30_days_or_from_the_future_are_left_out(network, caplog):
    serve_polls(
        network,
        poll_row("Old", "2026-11-30"),
        poll_row("Edge", "2026-12-01"),
        poll_row("Tomorrow", "2027-01-01"),
        poll_row("Later", "2027-01-03"),
    )

    assert [p.pollster for p in panel(network)] == ["Tomorrow", "Edge"]
    assert "Later" in caplog.text


@pytest.mark.parametrize(
    ("damage", "why"),
    [
        pytest.param({"principaux_enseignements": None}, "no text", id="no text"),
        pytest.param({"principaux_enseignements": "Terrain 1-2 décembre"}, "no scores", id="prose"),
        pytest.param(
            {"principaux_enseignements": HEAD + "Le Pen 30 · Mélenchon 20 · Lisnard 18"},
            "too few", id="three names",
        ),
        pytest.param({"principaux_enseignements": HEAD + SIX.replace("Le Pen 30", "Le Pen 90")},
                     "adds up to 153", id="scores above 101"),
        pytest.param({"principaux_enseignements": HEAD + SIX.replace("Attal 5", "Attal 1")},
                     "adds up to", id="scores far below 100"),
        pytest.param({"date_publication_iso": "soon"}, "date", id="no date"),
        pytest.param({"date_publication_iso": None}, "date", id="empty date"),
        pytest.param({"institut": None}, "pollster", id="no pollster"),
        pytest.param({"institut": ""}, "pollster", id="empty pollster"),
    ],
)
def test_a_row_that_cannot_be_read_is_skipped_with_a_warning(network, caplog, damage, why):
    serve_polls(network, poll_row("Broken", "2026-12-22", **damage), poll_row("Fine", "2026-12-20"))

    assert [p.pollster for p in panel(network)] == ["Fine"]
    assert "Broken" in caplog.text or why in caplog.text


def test_a_row_without_a_field_is_skipped_and_does_not_stop_the_rest(network):
    row = poll_row("Broken", "2026-12-22")
    del row["url_source"]
    serve_polls(network, row, poll_row("Fine", "2026-12-20"))

    assert [p.pollster for p in panel(network)] == ["Fine"]


def test_when_the_latest_poll_of_a_pollster_is_unreadable_its_previous_one_stands(network):
    serve_polls(
        network,
        poll_row("Elabe", "2026-12-22", principaux_enseignements="Terrain 1-2 décembre"),
        poll_row("Elabe", "2026-12-10"),
    )

    assert [p.published for p in panel(network)] == [date(2026, 12, 10)]


def test_the_betting_filter_runs_on_what_was_read_and_not_on_the_raw_text(network, caplog):
    raw = HEAD + SIX + " · Tondelier 2 contre 1 au dernier sondage · Lisnard 11 contre 12"
    serve_polls(network, poll_row(text=raw))

    [poll] = panel(network)

    assert not could_anchor(fetch_evidence(NOW, network))
    assert poll.pollster == "Ifop-Fiducial"
    assert not caplog.records


@pytest.mark.parametrize(
    "damage",
    [
        {"commanditaire": "Polymarket"},
        {"institut": "Les paris de Kalshi"},
        {"url_source": "https://polymarket.com/notice.pdf"},
        {"institut": "DeepSeek"},
    ],
)
def test_a_poll_whose_parsed_fields_could_anchor_a_juror_is_left_out_alone(network, damage, caplog):
    tainted = poll_row("Tainted", "2026-12-22", **damage)
    serve_polls(network, tainted, poll_row("Fine", "2026-12-20"))

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("Repère 2027")
    assert [p.pollster for p in evidence.panel] == ["Fine"]
    assert not could_anchor(evidence)
    assert "anchor" in caplog.text


def test_a_candidate_name_that_is_betting_talk_leaves_the_poll_out(network):
    text = HEAD + SIX.replace("Attal 5", "Polymarket 5")
    serve_polls(network, poll_row(text=text))

    assert panel(network) == ()


def test_the_panel_is_optional_and_the_reference_poll_is_not(network, caplog):
    network.served[DATASET_URL]["resources"] = [
        r for r in network.served[DATASET_URL]["resources"] if r["title"] != POLLS
    ]

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("Repère 2027")
    assert evidence.panel == ()
    assert evidence.poll.pollster == "Toluna Harris Interactive"
    assert "panel" in caplog.text


@pytest.mark.parametrize(
    "served",
    [
        OSError("down"),
        b"<html>",
        {"data": "nothing"},
        {"data": [{}], "links": {"next": "https://elsewhere.example/rows"}},
    ],
    ids=["down", "not json", "no rows", "another host"],
)
def test_a_polls_file_that_cannot_be_read_gives_an_empty_panel_and_the_day_goes_on(
    network, served, caplog
):
    network.served[network.file(POLLS)] = served

    evidence = fetch_evidence(NOW, network)

    assert evidence.source.startswith("Repère 2027")
    assert evidence.panel == ()
    assert "panel" in caplog.text


def test_the_panel_is_read_through_the_same_tabular_api(network):
    fetch_evidence(NOW, network)

    assert network.file(POLLS) in network.asked


def test_a_short_run_of_scores_before_the_first_hypothesis_is_not_mistaken_for_it(network):
    text = (
        "Le Pen 30 · Lisnard 20 · Le Pen 31 · Mélenchon 19 · Lisnard 18 · Glucksmann 12 · "
        "Philippe 9 · Attal 5"
    )
    serve_polls(network, poll_row(text=text))

    [poll] = panel(network)

    assert [(s.name, s.percent) for s in poll.scores][:3] == [
        ("Le Pen", 31.0),
        ("Mélenchon", 19.0),
        ("Lisnard", 18.0),
    ]
