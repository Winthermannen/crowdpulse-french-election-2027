"""The append-only ledger, data/predictions.csv. SPEC.md, "Data schema", explains it."""

import csv
import datetime
import io
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, Field, ValidationError

from fetchers.polymarket import EVENT_ID
from jury.answer import sum_to_one
from mcp_server.divergence import Forecast

DATA = Path(__file__).parents[2] / "data"
LEDGER = DATA / "predictions.csv"
COLUMNS = (
    "date,market_id,question,candidate,crowd_prob,ai_claude,ai_gemini,ai_deepseek,"
    "ai_avg,news_summary,actual_outcome"
).split(",")
PROBABILITY_COLUMNS = ("crowd_prob", "ai_claude", "ai_gemini", "ai_deepseek")


# Far below the 131,072 characters at which Python's csv module can no longer read a field back.
Text = Annotated[str, Field(min_length=1, max_length=10_000)]


class LedgerError(Exception):
    """The snapshot cannot be recorded or read. The ledger is unchanged."""


class Snapshot(BaseModel):
    """Everything recorded for one date."""

    date: datetime.date
    market_id: str
    question: Text
    news_summary: Text
    forecasts: list[Forecast]


def tracked_candidates() -> list[str]:
    """Return the names in data/candidates.json, in the order that jurors may see."""
    return json.loads((DATA / "candidates.json").read_text(encoding="utf-8"))["candidates"]


def is_recorded(path: Path, date: datetime.date) -> bool:
    return any(row["date"] == date.isoformat() for row in _read_rows(path))


def append_snapshot(path: Path, snapshot: Snapshot, candidates: Sequence[str]) -> int:
    """Append one row per candidate and return the number of rows added.

    A date that is already recorded is left as it is, and 0 is returned. A snapshot of another
    market, one that does not cover exactly `candidates`, or one whose probabilities do not sum
    to 1 is a `LedgerError`: the ledger is append-only, so a bad row cannot be taken back.
    """
    if is_recorded(path, snapshot.date):
        return 0
    _check(snapshot, candidates)
    shared = {
        "date": snapshot.date.isoformat(),
        "market_id": snapshot.market_id,
        "question": snapshot.question,
        "news_summary": snapshot.news_summary,
        "actual_outcome": "",
    }
    text = io.StringIO()
    writer = csv.DictWriter(text, COLUMNS, lineterminator="\n")
    for forecast in snapshot.forecasts:
        writer.writerow(shared | forecast.model_dump() | {"ai_avg": forecast.ai_avg})
    # One write for the whole day, so a crash cannot easily leave half of it behind.
    with path.open("a", encoding="utf-8", newline="") as file:
        file.write(text.getvalue())
    return len(snapshot.forecasts)


def read_snapshot(path: Path, date: datetime.date) -> Snapshot:
    """Return what is recorded for `date`."""
    rows = [row for row in _read_rows(path) if row["date"] == date.isoformat()]
    if not rows:
        raise LedgerError(f"{date} is not recorded in {path.name}")
    return _to_snapshot(path, rows)


def read_snapshots(path: Path) -> list[Snapshot]:
    """Return every recorded day, oldest first."""
    days: dict[str, list[dict[str, str]]] = {}
    for row in _read_rows(path):
        days.setdefault(row["date"], []).append(row)
    return [_to_snapshot(path, days[date]) for date in sorted(days)]


def _to_snapshot(path: Path, rows: Sequence[dict[str, str]]) -> Snapshot:
    """Combine the rows of one date."""
    shared = {name: rows[0][name] for name in ("date", "market_id", "question", "news_summary")}
    forecasts = [{name: row[name] for name in Forecast.model_fields} for row in rows]
    try:
        return Snapshot.model_validate(shared | {"forecasts": forecasts})
    except ValidationError as error:
        raise LedgerError(f"{path.name} is damaged at {rows[0]['date']}: {error}") from error


def _check(snapshot: Snapshot, candidates: Sequence[str]) -> None:
    if snapshot.market_id != EVENT_ID:
        raise LedgerError(f"market_id is {snapshot.market_id!r}, not {EVENT_ID!r}")
    given = Counter(forecast.candidate for forecast in snapshot.forecasts)
    tracked = Counter(candidates)
    if given != tracked:
        missing, surplus = list(tracked - given), list(given - tracked)
        raise LedgerError(
            "forecasts must hold every tracked candidate once: "
            f"missing {missing}, unknown or repeated {surplus}"
        )
    for column in PROBABILITY_COLUMNS:
        probabilities = [getattr(forecast, column) for forecast in snapshot.forecasts]
        if not sum_to_one(probabilities):
            total = sum(probabilities)
            raise LedgerError(f"{column} sums to {total:.4f} over the candidates, not 1")


def _read_rows(path: Path) -> list[dict[str, str]]:
    text = path.read_bytes().decode("utf-8")
    # Without the final newline, the next row would be glued to the last one.
    if not text.startswith(",".join(COLUMNS) + "\n") or not text.endswith("\n"):
        raise LedgerError(f"{path.name} has an unexpected header or no final newline")
    return list(csv.DictReader(io.StringIO(text, newline="")))
