"""Tests for data/jury_notes.csv: whose odds the jury explains, and how the reasons are kept."""

import datetime

import pytest
from fake_providers import ROOT

from jury.forecast import JuryReasons
from mcp_server.jury_notes import NotesError, append_notes, notes_beside, read_notes, to_explain
from mcp_server.ledger import LEDGER, Snapshot

DAY = datetime.date(2027, 1, 5)
LE_PEN = JuryReasons("Marine Le Pen", 'She leads, "by far".', "Her appeal,\nstill open.")


@pytest.fixture
def notes(tmp_path):
    return tmp_path / "jury_notes.csv"


def day(**averages):
    """A recorded day on which both jurors gave each candidate the same probability."""
    return Snapshot(
        date=DAY,
        market_id="79987",
        question="French Presidential Election Winner",
        news_summary="news",
        forecasts=[
            {"candidate": name, "crowd_prob": 0, "ai_claude": value, "ai_deepseek": value}
            for name, value in averages.items()
        ],
    )


def test_on_the_first_day_only_the_three_highest_are_explained():
    assert to_explain(day(A=0.05, B=0.4, C=0.2, D=0.35), None) == ["B", "D", "C"]


def test_a_candidate_that_moved_by_more_than_6_points_is_explained_too():
    before = day(A=0.40, B=0.30, C=0.20, D=0.08, E=0.02)

    # D falls 7 points and E rises 7. The three highest did not need to move.
    assert to_explain(day(A=0.40, B=0.30, C=0.20, D=0.01, E=0.09), before) == [
        "A",
        "B",
        "C",
        "E",
        "D",
    ]


@pytest.mark.parametrize(("low", "high"), [(0.01, 0.07), (0.1, 0.16), (0.08, 0.14)])
def test_exactly_6_points_is_not_more_than_6(low, high):
    before = day(A=0.3, B=0.3, C=0.3, D=low, E=high)

    # In binary floats, some of these differences are slightly more than 0.06.
    assert to_explain(day(A=0.3, B=0.3, C=0.3, D=high, E=low), before) == ["A", "B", "C"]


def test_other_is_not_one_of_the_three_but_is_explained_when_it_moves():
    now = day(A=0.3, B=0.2, C=0.1, D=0.05, Other=0.35)

    assert to_explain(now, None) == ["A", "B", "C"]
    assert to_explain(now, day(A=0.3, B=0.2, C=0.1, D=0.15, Other=0.25)) == [
        "Other",
        "A",
        "B",
        "C",
        "D",
    ]


def test_a_tie_for_third_place_goes_to_the_one_listed_first():
    now = day(A=0.4, B=0.3, C=0.15, D=0.15)
    now.forecasts[3] = now.forecasts[3].model_copy(update={"ai_claude": 0.16, "ai_deepseek": 0.14})

    # In binary floats, the average of 0.16 and 0.14 is slightly more than 0.15.
    assert to_explain(now, None) == ["A", "B", "C"]


def test_a_candidate_that_was_not_tracked_before_has_not_moved():
    before = day(A=0.4, B=0.3, C=0.3)

    assert to_explain(day(A=0.4, B=0.3, C=0.2, D=0.1), before) == ["A", "B", "C"]


def test_notes_are_read_back_as_they_were_written(notes):
    append_notes(notes, DAY, [LE_PEN])
    first = notes.read_bytes()
    later = DAY + datetime.timedelta(days=2)
    append_notes(notes, later, [JuryReasons("Other", "Ça bouge.", "A new name.")])

    assert notes.read_bytes().startswith(first)  # append-only
    assert read_notes(notes) == {
        DAY: [LE_PEN],
        later: [JuryReasons("Other", "Ça bouge.", "A new name.")],
    }


def test_a_day_is_never_written_twice(notes):
    append_notes(notes, DAY, [LE_PEN])
    before = notes.read_bytes()

    with pytest.raises(NotesError, match="2027-01-05"):
        append_notes(notes, DAY, [LE_PEN])

    assert notes.read_bytes() == before


def test_without_a_file_there_are_no_notes(notes):
    assert read_notes(notes) == {}


@pytest.mark.parametrize(
    "damage",
    [
        "not,the,header\n",
        "date,candidate,claude,deepseek",
        "date,candidate,claude,deepseek\nyesterday,A,x,y\n",
        "date,candidate,claude,deepseek\n2027-01-05,A,x\n",
        "date,candidate,claude,deepseek\n2027-01-05,A,x,y,z\n",
        "date,candidate,claude,deepseek\n2027-01-05,É,x,y\n",  # not UTF-8
    ],
)
def test_a_damaged_file_is_reported(notes, damage):
    notes.write_text(damage, encoding="latin-1")

    with pytest.raises(NotesError, match="jury_notes.csv"):
        read_notes(notes)


def test_the_repository_keeps_its_notes_beside_the_ledger():
    assert notes_beside(LEDGER) == ROOT / "data/jury_notes.csv"
    assert notes_beside(LEDGER).exists()  # the workflow adds it by name
    read_notes(notes_beside(LEDGER))
