"""Tests rewrite a README from a ledger. The expected numbers are worked out by hand."""

import datetime

import pytest
from fake_providers import ROOT

from mcp_server.ledger import COLUMNS, Snapshot, append_snapshot
from scoreboard import main

AROUND = ("# CrowdPulse\n\n## Scoreboard\n\n", "\n\n## Tests\n\nRun `pytest`.\n")
README = "<!-- scoreboard:start -->\nold\n<!-- scoreboard:end -->".join(AROUND)
CANDIDATES = ("Marine Le Pen", "Édouard Philippe", "Other")


@pytest.fixture
def ledger(tmp_path):
    path = tmp_path / "predictions.csv"
    path.write_text(",".join(COLUMNS) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def readme(tmp_path):
    path = tmp_path / "README.md"
    path.write_text(README, encoding="utf-8")
    return path


def record(ledger, date, **columns):
    """Record a day. Each column holds the probabilities of the three CANDIDATES."""
    forecasts = [
        {"candidate": name} | {column: values[i] for column, values in columns.items()}
        for i, name in enumerate(CANDIDATES)
    ]
    snapshot = Snapshot(
        date=date,
        market_id="79987",
        question="French Presidential Election Winner",
        news_summary="2 election headlines from 1 source",
        forecasts=forecasts,
    )
    assert append_snapshot(ledger, snapshot, CANDIDATES) == 3


def record_two_days(ledger):
    record(  # averages 0.47, 0.33, 0.20: gaps of -3, +3 and 0 points
        ledger,
        "2026-12-27",
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.36, 0.20),
        ai_gemini=(0.47, 0.33, 0.20),
        ai_deepseek=(0.50, 0.30, 0.20),
    )
    record(  # gaps of 0, -1 and +1 points
        ledger,
        "2026-12-29",
        crowd_prob=(0.30, 0.50, 0.20),
        ai_claude=(0.30, 0.49, 0.21),
        ai_gemini=(0.30, 0.49, 0.21),
        ai_deepseek=(0.30, 0.49, 0.21),
    )


def test_before_the_first_run_it_says_that_nothing_is_recorded(readme, ledger):
    main(readme, ledger)

    text = readme.read_text(encoding="utf-8")
    assert "No day is recorded yet." in text
    assert "no Brier Score before the election" in text
    assert "old" not in text
    assert text.startswith(AROUND[0]) and text.endswith(AROUND[1])


def test_it_shows_the_latest_day_and_the_gap_over_time(readme, ledger):
    record_two_days(ledger)

    main(readme, ledger)

    text = readme.read_text(encoding="utf-8")
    assert "2 days recorded, from 2026-12-27 to 2026-12-29." in text
    assert "no Brier Score before the election" in text
    # The crowd's favourite comes first.
    assert (
        "| Édouard Philippe | 50.00% | 49.00% | -1.00 | 49.00% | 49.00% | 49.00% |\n"
        "| Marine Le Pen | 30.00% | 30.00% | +0.00 | 30.00% | 30.00% | 30.00% |\n"
        "| Other | 20.00% | 21.00% | +1.00 | 21.00% | 21.00% | 21.00% |\n"
    ) in text
    assert "Diverging by 3 points or more: nobody." in text
    # (3 + 3 + 0) / 3 = 2 and (0 + 1 + 1) / 3 = 0.67, so 1.33 over both days.
    assert "| 2026-12-29 | 0.67 | 0 |\n| 2026-12-27 | 2.00 | 2 |\n" in text
    assert "1.33 points over all recorded days" in text


def test_it_names_the_candidates_that_diverge_on_the_latest_day(readme, ledger):
    record(
        ledger,
        "2026-12-27",
        crowd_prob=(0.50, 0.30, 0.20),
        ai_claude=(0.44, 0.36, 0.20),
        ai_gemini=(0.47, 0.33, 0.20),
        ai_deepseek=(0.50, 0.30, 0.20),
    )

    main(readme, ledger)

    text = readme.read_text(encoding="utf-8")
    assert "1 day recorded, on 2026-12-27." in text
    assert "Diverging by 3 points or more: Marine Le Pen (-3.00), Édouard Philippe (+3.00)." in text


def test_a_second_update_changes_nothing(readme, ledger):
    record_two_days(ledger)
    main(readme, ledger)
    before = readme.read_bytes()

    main(readme, ledger)

    assert readme.read_bytes() == before


def test_the_history_keeps_to_the_latest_14_days(readme, ledger):
    same = dict.fromkeys(("crowd_prob", "ai_claude", "ai_gemini", "ai_deepseek"), (0.5, 0.3, 0.2))
    for day in range(1, 17):
        record(ledger, datetime.date(2027, 1, day), **same)

    main(readme, ledger)

    text = readme.read_text(encoding="utf-8")
    assert "16 days recorded, from 2027-01-01 to 2027-01-16." in text
    history = [line for line in text.splitlines() if line.startswith("| 2027-")]
    assert history[0].startswith("| 2027-01-16 |")
    assert history[-1].startswith("| 2027-01-03 |")
    assert len(history) == 14


@pytest.mark.parametrize(
    "text",
    [
        "# No markers\n",
        "<!-- scoreboard:start -->\nno end\n",
        "<!-- scoreboard:end -->\n<!-- scoreboard:start -->\n",
        README + README,
    ],
)
def test_a_readme_without_one_clear_section_is_left_alone(readme, ledger, text):
    readme.write_text(text, encoding="utf-8")

    with pytest.raises(SystemExit, match="scoreboard:start"):
        main(readme, ledger)

    assert readme.read_text(encoding="utf-8") == text


def test_the_repository_readme_matches_the_repository_ledger(tmp_path):
    readme = tmp_path / "README.md"
    readme.write_bytes((ROOT / "README.md").read_bytes())

    main(readme, ROOT / "data/predictions.csv")

    assert readme.read_bytes() == (ROOT / "README.md").read_bytes()
