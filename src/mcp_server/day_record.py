"""One file per day, data/days/<date>.json. SPEC.md, "Day records", explains it."""

import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from fetchers.attention import Attention
from fetchers.evidence import Evidence
from fetchers.news import FailedFeed

PATTERN = "????-??-??.json"


class RecordError(Exception):
    """A day record cannot be written or read. What is recorded is unchanged."""


class PromptUsed(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str  # the label that the prompt's wording is released under
    # Version 2: of the template, with its blanks unfilled. From version 3: of fixed example
    # prompts, fully rendered, so that the wording the code writes around the evidence counts too.
    sha256: str


class JurorRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    model: str  # as the provider named it in its answer
    build: str = ""  # the provider's mark of the exact build, when it gives one
    answer: dict[str, Any]  # the juror's whole answer, as written


class HeadlineLink(BaseModel):
    """A headline that a juror read. Only where it came from and when: the outlets keep the
    copyright in their titles and summaries."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str
    link: str
    published: datetime.datetime


class DayRecord(BaseModel):
    """What the jurors saw and said on one day."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    date: datetime.date
    prompt: PromptUsed
    evidence: Evidence  # the polls used and the election facts, as the jurors read them
    headlines: list[HeadlineLink]
    failed_feeds: list[FailedFeed]
    jurors: dict[str, JurorRecord]
    # Who was flagged for public attention, and whose page views could not be read. `None` on the
    # days before prompt version 3, which had no such evidence: that is not the same as nobody.
    attention: Attention | None = None


def records_beside(ledger: Path) -> Path:
    """Return the folder of day records that belongs to a ledger."""
    return ledger.with_name("days")


def write_record(folder: Path, record: DayRecord) -> None:
    """Write the record of a day that has none. A record is never replaced."""
    path = folder / f"{record.date}.json"
    text = record.model_dump_json(indent=2) + "\n"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8", newline="") as file:
            file.write(text)
    except FileExistsError as error:
        raise RecordError(f"{path.name} exists already, and a record is never replaced") from error


def read_records(folder: Path) -> dict[datetime.date, DayRecord]:
    """Return every day record, by date. A folder that does not exist yet holds none."""
    records = {}
    for path in sorted(folder.glob(PATTERN)):
        try:
            record = DayRecord.model_validate_json(path.read_bytes())
        except ValidationError as error:
            raise RecordError(f"{path.name} is damaged: {error}") from error
        if f"{record.date}.json" != path.name:
            raise RecordError(f"{path.name} holds the record of {record.date}")
        records[record.date] = record
    return records


def series_start(records: dict[datetime.date, DayRecord]) -> datetime.date | None:
    """Return the first day of the series: the first day whose jurors read a poll and the facts.

    Days before it are the pilot, which had only the news. It is `None` until a day is recorded.
    """
    return min(records, default=None)
