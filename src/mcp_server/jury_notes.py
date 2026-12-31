"""The jurors' recorded reasons, data/jury_notes.csv. SPEC.md, "Jury notes", explains them."""

import csv
import datetime
import io
from collections.abc import Sequence
from dataclasses import astuple, fields
from pathlib import Path

from jury.forecast import JuryReasons
from mcp_server.ledger import Snapshot

HEADER = ["date", *(field.name for field in fields(JuryReasons))]
HIGHEST = 3
MOVE = 0.06
# In binary floats 0.16 - 0.10 is slightly more than 0.06. This absorbs that rounding error.
ROUNDING_ERROR = 1e-9


class NotesError(Exception):
    """The reasons cannot be recorded or read. The file is unchanged."""


def notes_beside(ledger: Path) -> Path:
    """Return where the reasons for the days in `ledger` are kept."""
    return ledger.with_name("jury_notes.csv")


def to_explain(day: Snapshot, previous: Snapshot | None) -> list[str]:
    """Return whose odds need a reason that day, the jury's highest first.

    They are the three highest candidates, and everyone who moved by more than 6 points since
    the `previous` recorded day. `Other` is nobody in particular, so it counts only if it moved.
    """
    # Rounded, so that a tie stays a tie: the candidate listed first then comes first.
    ranked = sorted(day.forecasts, key=lambda forecast: round(forecast.ai_avg, 9), reverse=True)
    names = [forecast.candidate for forecast in ranked]
    highest = [name for name in names if name != "Other"][:HIGHEST]
    changes = jury_changes(day, previous)
    return [name for name in names if name in highest or moved_sharply(changes.get(name, 0))]


def moved_sharply(change: float) -> bool:
    return abs(change) > MOVE + ROUNDING_ERROR


def jury_changes(day: Snapshot, previous: Snapshot | None) -> dict[str, float]:
    """Return how far the jury's average moved for every candidate recorded on both days."""
    before = {f.candidate: f.ai_avg for f in previous.forecasts} if previous else {}
    return {
        f.candidate: f.ai_avg - before[f.candidate] for f in day.forecasts if f.candidate in before
    }


def append_notes(path: Path, date: datetime.date, notes: Sequence[JuryReasons]) -> None:
    """Append one row per explained candidate. The first call creates the file."""
    if date in read_notes(path):
        raise NotesError(f"{path.name} already holds {date}")
    text = io.StringIO()
    writer = csv.writer(text, lineterminator="\n")
    if not path.exists():
        writer.writerow(HEADER)
    writer.writerows((date.isoformat(), *astuple(note)) for note in notes)
    with path.open("a", encoding="utf-8", newline="") as file:
        file.write(text.getvalue())


def read_notes(path: Path) -> dict[datetime.date, list[JuryReasons]]:
    """Return the reasons recorded for each date. A date without any is absent."""
    if not path.exists():
        return {}
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise NotesError(f"{path.name} is not UTF-8: {error}") from error
    header, *rows = csv.reader(io.StringIO(text, newline="")) if text else [[]]
    # Without the final newline, the next row would be glued to the last one.
    if header != HEADER or not text.endswith("\n"):
        raise NotesError(f"{path.name} has an unexpected header or no final newline")
    notes: dict[datetime.date, list[JuryReasons]] = {}
    for row in rows:
        try:
            date, *reasons = row
            notes.setdefault(datetime.date.fromisoformat(date), []).append(JuryReasons(*reasons))
        except (TypeError, ValueError) as error:
            raise NotesError(f"{path.name} is damaged at {row}: {error}") from error
    return notes
