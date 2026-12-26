"""Tests build the dashboard page from a ledger. The expected numbers are worked out by hand."""

import datetime
import re

import pytest
from fake_providers import ROOT

from dashboard import SPEC, main, spec_sources
from fetchers.news import FEEDS
from mcp_server.ledger import COLUMNS, Snapshot, append_snapshot

CANDIDATES = ("Marine Le Pen", "Édouard Philippe", "Other")
SAME = dict.fromkeys(("crowd_prob", "ai_claude", "ai_gemini", "ai_deepseek"), (0.5, 0.3, 0.2))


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


def record(ledger, date, news="3 election headlines from 2 sources: lacroix 2, mediapart 1", **columns):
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
        ai_gemini=(0.47, 0.33, 0.20),
        ai_deepseek=(0.50, 0.30, 0.20),
    )
    record(
        ledger,
        "2026-12-29",
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_gemini=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )


def test_before_the_first_run_it_says_that_nothing_is_recorded(page):
    text = page()

    assert "No day is recorded yet." in text
    assert "<svg" not in text.split("<h2>News sources</h2>")[0]  # nothing to draw
    assert "no winner" in text and "no Brier Score" in text
    assert "<table" in text  # the sources are still shown


def test_one_day_is_drawn_as_points_and_listed(ledger, page):
    record(ledger, "2026-12-27", **SAME)

    text = page()

    assert "1 day recorded, on 2026-12-27." in text
    assert text.count("<circle") >= 2 * len(CANDIDATES)  # crowd and jury, per candidate
    assert "<polyline" not in text  # one point has no line


def test_it_shows_each_candidate_with_the_crowd_and_the_jury_side_by_side(ledger, page):
    record_two_days(ledger)

    text = page()

    assert "2 days recorded, from 2026-12-27 to 2026-12-29." in text
    for name in CANDIDATES:
        assert f"<h3>{name}</h3>" in text
    # One line for the crowd and one for the jury, per candidate.
    assert text.count('<polyline class="crowd"') == len(CANDIDATES)
    assert text.count('<polyline class="jury"') == len(CANDIDATES)


def test_the_table_holds_every_day_with_each_jurors_own_answer(ledger, page):
    record_two_days(ledger)

    text = page()

    # Columns: crowd, Claude, Gemini, DeepSeek, jury average, gap in points.
    assert (
        "<tr><td>Marine Le Pen</td><td>50.00%</td><td>44.00%</td><td>47.00%</td><td>50.00%</td>"
        "<td>47.00%</td><td>-3.00</td></tr>"
    ) in text
    assert "<th>Claude</th>" in text and "<th>Gemini</th>" in text and "<th>DeepSeek</th>" in text
    assert text.index('id="day-2026-12-29"') < text.index('id="day-2026-12-27"')  # latest first


def test_the_gap_chart_marks_the_alert_line(ledger, page):
    record_two_days(ledger)

    text = page()

    assert text.count('class="alert-line"') == 2  # +3 and -3 points
    assert "3 percentage points" in text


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

    day = text.split('id="day-2026-12-27"')[1].split("</section>")[0]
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

    assert "60 days recorded, from 2027-01-01 to 2027-03-01." in text
    assert text.count("<polyline") >= 2 * len(CANDIDATES)


def test_running_it_twice_changes_nothing(tmp_path, ledger):
    record_two_days(ledger)
    before = ledger.read_bytes()
    main(tmp_path / "site", ledger)
    first = (tmp_path / "site" / "index.html").read_bytes()

    main(tmp_path / "site", ledger)

    assert (tmp_path / "site" / "index.html").read_bytes() == first
    assert ledger.read_bytes() == before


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
