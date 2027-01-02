"""Tests build the dashboard page from a ledger. The expected numbers are worked out by hand."""

import datetime
import re
from html import unescape

import pytest
from fake_providers import ROOT
from test_day_record import record as day_record

from dashboard.charts import scale_for
from dashboard.page import SPEC, main
from dashboard.sources import spec_sources
from fetchers.attention import Attention
from fetchers.news import FEEDS, FailedFeed
from jury.forecast import JuryReasons
from mcp_server.day_record import records_beside, write_record
from mcp_server.jury_notes import append_notes, notes_beside
from mcp_server.ledger import COLUMNS, Snapshot, append_snapshot

CANDIDATES = ("Marine Le Pen", "Édouard Philippe", "Other")
UNCHECKED = "Written by the AI models and not fact-checked."
SAME = dict.fromkeys(("crowd_prob", "ai_claude", "ai_deepseek"), (0.5, 0.3, 0.2))


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_text(",".join(COLUMNS) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def page(tmp_path, ledger):
    """Build the page from the ledger as it is when the test asks, and return its text."""

    def build():
        main(tmp_path / "site", ledger)
        return (tmp_path / "site" / "index.html").read_text(encoding="utf-8")

    return build


def record(
    ledger, date, news="3 election headlines from 2 sources: lacroix 2, mediapart 1", **columns
):
    """Record a day. Each column holds the probabilities of the three CANDIDATES."""
    forecasts = [
        {"candidate": name} | {column: values[i] for column, values in columns.items()}
        for i, name in enumerate(CANDIDATES)
    ]
    snapshot = Snapshot(
        date=date,
        market_id="79987",
        question="French Presidential Election Winner",
        news_summary=news,
        forecasts=forecasts,
    )
    assert append_snapshot(ledger, snapshot, CANDIDATES) == 3


def record_two_days(ledger):
    record(
        ledger,
        "2026-12-27",
        news=(
            "4 election headlines from 3 sources, published 2026-12-20 to 2026-12-26: "
            "lacroix 2, mediapart 1, franceinfo 1"
        ),
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.36, 0.20),
        ai_deepseek=(0.50, 0.30, 0.20),
    )
    record(
        ledger,
        "2026-12-29",
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )


def section(page, name):
    """The part of the page under one heading, as HTML."""
    return page.split(f'<section id="{name}"')[1].split("</section>")[0]


def words(html):
    """What a reader sees of it: the text, without tags and with single spaces."""
    html = re.sub(r"<(style|title).*?</\1>", " ", html, flags=re.DOTALL)
    html = re.sub(r"</?(strong|b|a)\b[^>]*>", "", html)  # these do not separate words
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def body_rows(html):
    """The rows of the first table in it, without the header."""
    return [row.split("</tr>")[0].partition(">")[2] for row in html.split("<tr")[2:]]


def panel(page, name):
    """One candidate's chart over time."""
    [found] = [
        part.split("</figure>")[0]
        for part in section(page, "trend").split("<figure")[1:]
        if name in words(part.split("</figcaption>")[0].partition(">")[2])
    ]
    return found


def test_before_the_first_run_it_says_that_nothing_is_recorded(page):
    text = page()

    assert "No day is recorded yet." in words(text)
    assert "<table" not in text.split('<section id="sources"')[0]
    assert 'class="trend"' not in text  # nothing to draw
    assert "no winner" in text and "no Brier Score" in text
    assert 'id="source-lacroix"' in text  # the sources are still shown


def test_the_page_opens_with_what_each_forecaster_says_about_the_crowds_favourite(ledger, page):
    record_two_days(ledger)

    text = page()

    assert "CrowdPulse The favouritesLatest" in words(text)  # the day may be over by the time it is read
    lede = words(section(text, "top"))
    assert "Who will win the French presidency in 2027?" in lede
    assert (
        "As of 29 December 2026 The crowd gives Édouard Philippe a 50% chance. "
        "Claude says 49%, DeepSeek 49%."
    ) in lede


def test_the_largest_split_is_named_without_saying_who_is_right(ledger, page):
    record(
        ledger,
        "2026-12-27",
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.50, 0.09, 0.41),
        ai_deepseek=(0.50, 0.11, 0.39),
    )

    lede = words(section(page(), "top"))

    # `Other` differs as much, but it is nobody in particular.
    assert (
        "Crowd and jury are furthest apart on Édouard Philippe: 30% from the crowd, 10% from the jury."
        in lede
    )


def test_every_candidate_is_placed_by_the_crowd_and_both_jurors_on_one_scale(ledger, page):
    record_two_days(ledger)

    today = section(page(), "today")

    assert "29 December 2026" in words(today)
    rows = body_rows(today)
    assert [words(row) for row in rows] == [
        "Édouard Philippe 50.0% 49.0% 49.0% 49.0%",
        "Marine Le Pen 30.0% 30.0% 30.0% 30.0%",
        "Other 20.0% 21.0% 21.0% 21.0%",
    ]
    # The axis ends at 50%, so 30% sits at 60% of its width.
    for forecaster in ("crowd", "claude", "deepseek"):
        assert re.search(rf'class="spot {forecaster}" style="left:60.00%"', rows[1])


def test_one_day_is_drawn_as_labelled_points_without_lines(ledger, page):
    record(ledger, "2026-12-27", **SAME)

    text = page()

    assert "1 day recorded" in words(text)
    assert "<polyline" not in text  # one point has no line
    assert "lines start with the second recorded day" in words(section(text, "trend"))
    for name in CANDIDATES:
        chart = panel(text, name)
        assert words(chart).count("Crowd") == 1
        for forecaster in ("crowd", "claude", "deepseek"):
            assert chart.count(f'href="#mark-{forecaster}"') == 1


def test_each_candidate_has_the_crowd_and_both_jurors_on_the_same_axes(ledger, page):
    record_two_days(ledger)
    record(
        ledger,
        "2026-12-30",
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )

    text = page()

    assert "3 days recorded" in words(text)
    for name in CANDIDATES:
        chart = panel(text, name)
        assert chart.count("<svg") == 1
        for forecaster in ("crowd", "claude", "deepseek"):
            # The 29th and 30th are joined. Nothing is recorded for the 28th, and it shows.
            assert chart.count(f'<polyline class="line {forecaster}"') == 1
            assert chart.count(f'<line class="bridge {forecaster}"') == 1
            assert chart.count(f'<circle class="{forecaster}"') == 1  # the 27th stands alone
    chart = words(panel(text, "Marine Le Pen"))
    assert "Crowd 30%" in chart and "Claude 30%" in chart and "DeepSeek 30%" in chart
    assert "27 Dec · Crowd 50% · Claude 44% · DeepSeek 50%" in chart  # the readout on hover


@pytest.mark.parametrize("highest", [0.015, 0.04, 0.2, 0.47, 0.6, 0.65, 0.85, 0.95, 1.0])
def test_an_axis_ends_on_one_of_its_evenly_spaced_lines(highest):
    ticks = scale_for(highest).ticks

    assert ticks[0] == 0 and ticks[-1] == pytest.approx(scale_for(highest).top)
    assert ticks[-1] >= highest


def test_a_candidate_who_is_no_longer_recorded_says_until_when(ledger, page):
    record(ledger, "2026-12-27", **SAME)
    snapshot = Snapshot(
        date="2026-12-28",
        market_id="79987",
        question="French Presidential Election Winner",
        news_summary="news",
        forecasts=[
            {"candidate": name, "crowd_prob": 0.5, "ai_claude": 0.5, "ai_deepseek": 0.5}
            for name in ("Marine Le Pen", "Other")
        ],
    )
    append_snapshot(ledger, snapshot, ("Marine Le Pen", "Other"))

    text = page()

    assert "last recorded on 27 December 2026" in words(panel(text, "Édouard Philippe"))
    assert "last recorded" not in words(panel(text, "Marine Le Pen"))


def test_a_candidate_with_small_chances_is_drawn_on_a_smaller_scale(ledger, page):
    record(
        ledger,
        "2026-12-27",
        crowd_prob=(0.56, 0.40, 0.04),
        ai_claude=(0.56, 0.40, 0.04),
        ai_deepseek=(0.57, 0.39, 0.04),
    )

    text = page()

    assert "60%" in words(panel(text, "Marine Le Pen"))  # the shared axis of the leading ones
    assert "60%" in words(panel(text, "Édouard Philippe"))
    assert "60%" not in words(panel(text, "Other"))
    assert "smaller scale" in words(section(text, "trend"))


# --- The jury's reasons ---


def explain(ledger, date, *names):
    append_notes(
        notes_beside(ledger),
        datetime.date.fromisoformat(date),
        [JuryReasons(name, f"Claude on {name}.", f"DeepSeek on {name}.") for name in names],
    )


def test_the_latest_days_reasons_stand_beside_each_jurors_odds(ledger, page):
    record(ledger, "2026-12-26", **SAME)
    record_two_days(ledger)
    explain(ledger, "2026-12-27", "Other")
    explain(ledger, "2026-12-29", "Édouard Philippe", "Marine Le Pen")

    why = words(section(page(), "why"))

    assert (
        "Claude 49% Claude on Édouard Philippe. DeepSeek 49% DeepSeek on Édouard Philippe." in why
    )
    assert why.index("on Édouard Philippe") < why.index("on Marine Le Pen")
    assert "on Other" not in why
    # The jury's average: Philippe 33% to 49%, Le Pen 47% to 30%.
    assert "Up 16.0 points since 27 Dec" in why
    assert "Down 17.0 points since 27 Dec" in why


def test_an_earlier_days_reasons_stay_with_that_day(ledger, page):
    record_two_days(ledger)
    explain(ledger, "2026-12-27", "Marine Le Pen")
    explain(ledger, "2026-12-29", "Édouard Philippe")

    text = page()

    assert "Claude on Marine Le Pen." in words(day_of(text, "2026-12-27"))
    assert "Claude on Édouard Philippe." not in words(day_of(text, "2026-12-27"))


def test_a_day_without_reasons_says_so(ledger, page):
    record(ledger, "2026-12-27", **SAME)

    text = page()

    assert "No reasons are recorded for 27 December 2026" in words(section(text, "why"))
    assert UNCHECKED not in words(text)  # there is nothing to warn about


def test_reasons_are_labelled_as_unchecked_ai_text_wherever_they_stand(ledger, page):
    record_two_days(ledger)
    explain(ledger, "2026-12-27", "Marine Le Pen")
    explain(ledger, "2026-12-29", "Édouard Philippe")

    text = page()

    assert UNCHECKED in words(section(text, "why"))
    assert UNCHECKED in words(day_of(text, "2026-12-27"))


def test_an_unusable_reason_is_named_as_such_beside_the_odds(ledger, page):
    record(ledger, "2026-12-27", **SAME)
    append_notes(
        notes_beside(ledger),
        datetime.date(2026, 12, 27),
        [JuryReasons("Marine Le Pen", "", "She leads.")],
    )

    why = words(section(page(), "why"))

    assert "Claude 50% No usable reason given. DeepSeek 50% She leads." in why


def test_a_reason_cannot_add_markup(ledger, page):
    record(ledger, "2026-12-27", **SAME)
    append_notes(
        notes_beside(ledger),
        datetime.date(2026, 12, 27),
        [JuryReasons("Marine Le Pen", "<script>alert(1)</script>", "<b>bold</b>")],
    )

    text = page()

    assert "<script" not in text and "<b>bold" not in text
    assert "&lt;script&gt;" in text


def test_damaged_notes_build_no_page(tmp_path, ledger):
    notes_beside(ledger).write_text("not,the,header\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="not built.*jury_notes.csv"):
        main(tmp_path / "site", ledger)

    assert not (tmp_path / "site").exists()


# --- Every day, and the gap ---


def day_of(page, date):
    return page.split(f'<details id="day-{date}"')[1].split("</details>")[0]


def test_the_table_holds_every_day_with_each_jurors_own_answer(ledger, page):
    record_two_days(ledger)

    text = page()

    day = day_of(text, "2026-12-27")
    assert "Candidate Crowd Claude DeepSeek AI jury Gap" in words(day)
    assert "Marine Le Pen 50.00% 44.00% 50.00% 47.00% −3.00" in words(day)
    assert text.index('id="day-2026-12-29"') < text.index('id="day-2026-12-27"')  # latest first


def test_the_gap_is_shown_for_everyone_with_the_alert_line(ledger, page):
    record(
        ledger,
        "2026-12-27",
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.35, 0.21),
        ai_deepseek=(0.44, 0.34, 0.22),
    )

    gap = section(page(), "gap")

    assert "2 of 3 candidates are at or past the alert line of 3 percentage points" in words(gap)
    # The mean of 6, 4.5 and 1.5 points.
    assert "4.00 points" in words(gap)
    rows = body_rows(gap)
    assert [words(row) for row in rows] == [
        "Marine Le Pen −6.0",
        "Édouard Philippe +4.5",
        "Other +1.5",
    ]
    for row in rows:
        assert row.count('class="alert-line"') == 2  # +3 and -3
        assert row.count('class="alert-band"') == 1  # between them, over time


def test_it_names_no_winner_and_no_leader(ledger, page):
    record_two_days(ledger)

    text = page()

    assert "no winner" in text
    assert "no Brier Score" in text
    assert "no leader" in text
    assert "not who is right" in text


def test_it_lists_every_news_source_with_its_name_and_link(page):
    text = page()

    assert len(FEEDS) == 46
    for feed in FEEDS:
        assert f'id="source-{feed.name}"' in text
        assert f'href="{feed.url}"' in text
    assert "La Croix" in text and "Mediapart" in text
    assert "currently configured" in text  # earlier days may have used others


def test_the_source_list_is_the_one_the_fetcher_reads():
    sources = spec_sources(SPEC.read_text(encoding="utf-8"))

    assert [source.id for source in sources] == [feed.name for feed in FEEDS]
    assert [source.feed for source in sources] == [feed.url for feed in FEEDS]


def test_a_day_shows_which_sources_fed_it(ledger, page):
    record_two_days(ledger)

    text = page()

    day = day_of(text, "2026-12-27")
    assert "4 election headlines from 3 sources" in day
    assert '<a href="#source-lacroix">La Croix</a> 2' in day
    assert '<a href="#source-mediapart">Mediapart</a> 1' in day
    assert "franceinfo 1 (no longer configured)" in day


def test_a_summary_it_cannot_read_is_shown_as_recorded(ledger, page):
    record(ledger, "2026-12-27", news="2 election headlines from 1 source", **SAME)

    text = page()

    assert "2 election headlines from 1 source" in text


def test_text_from_the_ledger_cannot_add_markup(ledger, page):
    record(ledger, "2026-12-27", news="<script>alert(1)</script>", **SAME)

    text = page()

    assert "<script>" not in text
    assert "&lt;script&gt;" in text


def test_many_days_still_render(ledger, page):
    for day in range(1, 61):
        date = datetime.date(2027, 1, 1) + datetime.timedelta(days=day - 1)
        record(ledger, date.isoformat(), **SAME)

    text = page()

    assert "60 days recorded, from 1 January 2027 to 1 March 2027" in words(text)
    assert text.count('<polyline class="line') == 3 * len(CANDIDATES)
    recent, earlier = section(text, "record").split('<details class="earlier"')
    assert recent.count('id="day-') == 14
    assert "46 earlier days" in words(earlier) and earlier.count('id="day-') == 46


def test_running_it_twice_changes_nothing(tmp_path, ledger):
    record_two_days(ledger)
    before = ledger.read_bytes()
    main(tmp_path / "site", ledger)
    first = (tmp_path / "site" / "index.html").read_bytes()

    main(tmp_path / "site", ledger)

    assert (tmp_path / "site" / "index.html").read_bytes() == first
    assert ledger.read_bytes() == before


def test_the_page_needs_no_script_and_no_request(ledger, page):
    record_two_days(ledger)

    text = page()

    assert "<script" not in text
    assert not re.search(r"<(link|img|iframe)|@import|url\((?!data:)", text)


def test_a_damaged_ledger_builds_no_page(tmp_path, ledger):
    ledger.write_text("not,the,header\n", encoding="utf-8")

    with pytest.raises(SystemExit, match="not built"):
        main(tmp_path / "site", ledger)

    assert not (tmp_path / "site").exists()


def test_the_repository_ledger_builds(tmp_path):
    main(tmp_path / "site", ROOT / "data/predictions.csv")

    assert (tmp_path / "site" / "index.html").exists()


def test_the_readme_title_names_the_election_and_links_the_dashboard():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert readme.startswith("# CrowdPulse: 2027 French Presidential Election\n")
    assert re.search(r"\[[^\]]*dashboard[^\]]*\]\(https://[^)]+\)", readme, re.IGNORECASE)


# --- The poll and the series ---


def with_records(ledger, *days, **changes):
    for day in days:
        write_record(
            records_beside(ledger), day_record(datetime.date.fromisoformat(day), **changes)
        )


def test_before_any_day_record_the_page_says_that_the_series_has_not_started(ledger, page):
    record_two_days(ledger)

    text = page()

    lede = words(text.split('<section id="top">')[1].split("</section>")[0])
    assert "The series has not started." in lede
    assert "a pilot, when the jurors read only the news" in lede
    assert "the latest poll" in lede  # it says what the next run adds
    rule = lede.split("The rule")[1]
    assert "poll" not in rule, "the pilot days read only the news"
    assert text.count("pilot, news only") == 2
    assert "start of the series" not in text
    assert 'id="poll"' not in text and 'href="#poll"' not in text


def test_the_rule_names_what_the_jurors_of_prompt_version_3_read(ledger, page):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29", attention=Attention())

    rule = words(page().split('<section id="top">')[1].split("</section>")[0]).split("The rule")[1]

    assert "the latest poll of each pollster" in rule
    assert "the basic facts of the election" in rule
    assert "whose Wikipedia page people read far more than usual" in rule
    assert "the latest poll and the basic facts" not in rule


def test_the_poll_section_says_what_else_the_jurors_of_version_3_read(ledger, page):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29", attention=Attention())

    poll = words(page().split('<section id="poll">')[1].split("</section>")[0])

    assert "They also read the latest poll of each pollster, which this page does not list" in poll
    assert "nothing else is added to the news" not in poll
    assert "the latest poll of each pollster and whose Wikipedia page" in poll


def test_the_page_marks_the_first_day_of_the_series_and_the_pilot_before_it(ledger, page):
    record_two_days(ledger)  # 2026-12-27, 2026-12-29
    with_records(ledger, "2026-12-29")

    text = page()

    lede = words(text.split('<section id="top">')[1].split("</section>")[0])
    assert "The series started on 29 December 2026" in lede
    assert "Earlier days are a pilot with the news alone, and do not count." in lede
    assert "the latest poll and the basic facts of the election" in lede.split("The rule")[1]
    days = {
        day: part.split("</summary>")[0]
        for day, part in (
            (m, text.split(f'<details id="day-{m}"')[1]) for m in ("2026-12-27", "2026-12-29")
        )
    }
    assert "pilot, news only" in days["2026-12-27"]
    assert "start of the series" not in days["2026-12-27"]
    assert "start of the series" in days["2026-12-29"]
    assert "pilot, news only" not in days["2026-12-29"]


def test_the_mean_gap_leaves_out_the_pilot_once_the_series_has_started(ledger, page):
    record_two_days(ledger)  # mean gaps 2.00 and 0.67 points
    with_records(ledger, "2026-12-29")

    note = words(section(page(), "gap"))

    assert (
        "Over the 1 day of the series, without the pilot, and all candidates, "
        "the mean gap is 0.67 points" in note
    )


def test_the_poll_the_jurors_read_is_shown_with_pollster_sponsor_dates_and_notice(ledger, page):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    text = page()

    poll = words(section(text, "poll"))
    assert "On 29 December 2026 both jurors read this poll together with the news." in poll
    assert "It is one poll, not an average, and it was 9 days old." in poll
    assert (
        "Toluna Harris Interactive for M6, RTL et L'Express, fieldwork 15-17 décembre 2026" in poll
    )
    assert "2 059 inscrits, dated 20 December 2026 (notice)" in poll
    assert "Marine Le Pen 31%" in poll and "Jean-Luc Mélenchon 19%" in poll
    assert (
        "M. Le Pen 50% against D. Lisnard 50% (Toluna Harris Interactive, dated 20 December 2026"
        in poll
    )
    assert "Source: Repère 2027, on data.gouv.fr, under the Licence Ouverte 2.0." in poll
    assert "Candidacies checked on 25 December 2026." in poll
    assert "margins of error" in poll and "Commission des sondages" in poll
    assert "A poll is a snapshot, not a forecast." in poll
    assert 'href="https://www.commission-des-sondages.fr/files/notices/2026/decembre/10442' in text
    assert '<a href="#poll">The poll</a>' in text


def test_a_day_names_its_poll_prompt_and_models_and_links_its_record(ledger, page):
    record_two_days(ledger)
    with_records(ledger, "2026-12-29")

    day = words(page().split('<details id="day-2026-12-29"')[1].split("</details>")[0])

    assert "Poll: Toluna Harris Interactive for M6, RTL et L'Express, dated 20 December 2026" in day
    assert "Prompt version 2. Models: claude claude-opus-5-6." in day
    assert "The whole day record lists the 1 headline links and each juror’s full answer." in day


def test_feeds_that_failed_are_listed_with_the_day(ledger, page):
    record_two_days(ledger)
    failed = [FailedFeed("melenchon2027", "HTTP Error 403: Forbidden")]
    with_records(ledger, "2026-12-29", failed_feeds=failed)

    day = words(page().split('<details id="day-2026-12-29"')[1].split("</details>")[0])

    assert "Feeds that failed that day: melenchon2027: HTTP Error 403: Forbidden" in day


def test_a_pilot_day_says_it_has_no_poll_and_no_record(ledger, page):
    record_two_days(ledger)

    day = words(page().split('<details id="day-2026-12-27"')[1].split("</details>")[0])

    assert "Pilot day: the jurors read only the news, so no poll and no day record." in day


def test_text_from_a_day_record_cannot_add_markup(ledger, page):
    record_two_days(ledger)
    base = day_record(datetime.date(2026, 12, 29))
    poll = base.evidence.poll
    loud = base.model_copy(
        update={
            "evidence": base.evidence.__class__(
                **{
                    **vars(base.evidence),
                    "poll": poll.__class__(
                        **{**vars(poll), "pollster": "<script>alert(1)</script>"}
                    ),
                }
            )
        }
    )
    write_record(records_beside(ledger), loud)

    text = page()

    assert "<script" not in text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in text


def test_a_damaged_day_record_builds_no_page(tmp_path, ledger):
    record_two_days(ledger)
    folder = records_beside(ledger)
    folder.mkdir()
    (folder / "2026-12-29.json").write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit, match="not built.*2026-12-29.json"):
        main(tmp_path / "site", ledger)

    assert not (tmp_path / "site").exists()


def test_a_series_with_no_pilot_before_it_does_not_mention_one(ledger, page):
    record(ledger, "2026-12-29", **SAME)
    with_records(ledger, "2026-12-29")

    lede = words(page().split('<section id="top">')[1].split("</section>")[0])

    assert "The series started on 29 December 2026" in lede
    assert "pilot" not in lede


def test_the_page_lists_only_what_the_jurors_really_read(ledger, page):
    record(ledger, "2026-12-29", **SAME)
    evidence = day_record(datetime.date(2026, 12, 29)).evidence
    bare = evidence.__class__(**{**vars(evidence), "candidacies": (), "events": (), "duels": ()})
    with_records(ledger, "2026-12-29", evidence=bare)

    poll = words(section(page(), "poll"))

    assert "The jurors read the poll; nothing else is added to the news." in poll
    assert "Run-off polls" not in poll


# --- The three favourites ---


def record_favourites(ledger, day="2026-12-29"):
    """Le Pen, Philippe and Other; Philippe leads the crowd, and is sixth in the recorded poll."""
    record(
        ledger,
        day,
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )


def test_the_page_opens_its_sections_with_the_three_favourites_of_the_crowd(ledger, page):
    record_favourites(ledger)
    with_records(ledger, "2026-12-29")

    text = page()

    assert text.index('<section id="top"') < text.index('<section id="favourites"')
    assert text.index('<section id="favourites"') < text.index('<section id="today"')
    assert '<a href="#favourites">The favourites</a>' in text
    cards = words(section(text, "favourites"))
    assert cards.index("1. Édouard Philippe 50.0% crowd") < cards.index("2. Marine Le Pen 30.0%")
    assert "Other" not in cards, "only a named candidate can be a favourite"
    assert cards.count("crowd") >= 2


def test_a_favourite_is_explained_only_from_the_poll_the_facts_and_the_headlines(ledger, page):
    record_favourites(ledger)
    with_records(ledger, "2026-12-29")

    cards = words(section(page(), "favourites"))

    assert "Toluna Harris Interactive’s poll, dated 20 December 2026, has Marine Le Pen at 31%" in cards
    assert "in place 1" in cards
    assert "In a run-off poll dated 20 December 2026 (Toluna Harris Interactive), Marine Le Pen" in cards
    assert "has 50% against D. Lisnard with 50%" in cards
    assert "says Marine Le Pen has declared a candidacy for Rassemblement national" in cards
    assert "The 1 headlines of the day are kept as links only" in cards
    assert "cannot say what the news said" in cards


def test_the_poll_pointing_the_same_way_still_leaves_the_reason_uncertain(ledger, page):
    record_favourites(ledger)
    with_records(ledger, "2026-12-29")

    cards = words(section(page(), "favourites"))
    le_pen = cards.split("2. Marine Le Pen")[1]

    assert "The poll points the same way" in le_pen
    assert "the full reason is uncertain" in le_pen


def test_a_favourite_the_evidence_does_not_explain_is_said_to_be_uncertain(ledger, page):
    record(
        ledger,
        "2026-12-29",
        crowd_prob=(0.05, 0.60, 0.35),
        ai_claude=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )
    with_records(ledger, "2026-12-29")

    cards = words(section(page(), "favourites"))
    philippe = cards.split("1. Édouard Philippe")[1].split("2.")[0]

    assert "in place 5" in philippe
    assert "The evidence held here does not explain this price. The reason is uncertain" in philippe


def test_without_a_day_record_the_page_invents_no_reason(ledger, page):
    record_favourites(ledger)

    cards = words(section(page(), "favourites"))

    assert "No poll or election facts are recorded for this day" in cards
    assert "The reason is unknown" in cards
    assert "<li>" not in section(page(), "favourites")


def test_text_from_the_evidence_cannot_add_markup_to_a_favourite(ledger, page):
    from dataclasses import replace

    record_favourites(ledger)
    base = day_record(datetime.date(2026, 12, 29))
    evidence = replace(base.evidence, source="<script>alert(1)</script>")
    write_record(records_beside(ledger), base.model_copy(update={"evidence": evidence}))

    text = section(page(), "favourites")

    assert "<script>" not in text and "&lt;script&gt;" in text


def test_no_day_means_no_favourites(page):
    assert 'id="favourites"' not in page()


def test_only_the_dashboard_knows_the_favourites():
    """The jurors' briefing, prompt and answers never read what the page says of the odds."""
    for path in (ROOT / "src" / "jury").glob("*.py"):
        assert "dashboard" not in path.read_text(encoding="utf-8"), path.name
