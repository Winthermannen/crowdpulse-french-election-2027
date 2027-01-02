"""Builds the one document that the site is made from. SPEC.md, "Dashboard", explains the site.

Everything the site says about a day is read and worked out here, from the ledger, the jury notes,
the day records, SPEC.md and the feed list. `web/` only lays it out: it reads the document, never
the data files. The types in `web/src/lib/site.ts` describe the same fields.
"""

import json
import re
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date as Date
from itertools import pairwise
from pathlib import Path
from statistics import fmean

from pydantic import ValidationError

from dashboard.reading import Reading, plain, read_evidence
from dashboard.sources import Source, known_sources, read_summary
from fetchers.evidence import Duel, Score
from fetchers.news import FEEDS, FailedFeed
from jury.answer import CandidateForecast
from jury.forecast import JuryReasons
from mcp_server.day_record import (
    DayRecord,
    JurorRecord,
    RecordError,
    read_records,
    records_beside,
    series_start,
)
from mcp_server.divergence import THRESHOLD, Forecast, flag_divergences
from mcp_server.jury_notes import NotesError, jury_changes, notes_beside, read_notes
from mcp_server.ledger import LEDGER, LedgerError, Snapshot, read_snapshots
from scoreboard import mean_gap

ROOT = Path(__file__).parents[2]
SPEC = ROOT / "SPEC.md"
DATA = ROOT / "web" / "data" / "site.json"
REPOSITORY = "https://github.com/Winthermannen/crowdpulse-french-election-2027"
LEADERS = 5  # the named candidates with the highest crowd odds, whom the site puts first
OTHER = "Other"  # stands for everyone who is not tracked, so it is nobody in particular


@dataclass(frozen=True)
class Reasons:
    """Each juror's own words for its own number. Empty if it gave no usable reason."""

    claude: str
    deepseek: str


@dataclass(frozen=True)
class Odds:
    """One candidate on one day. Every probability is a share from 0 to 1."""

    name: str
    slug: str | None  # of the candidate's page; `Other` has none
    crowd: float
    claude: float
    deepseek: float
    jury: float
    gap: float  # the jury minus the crowd
    diverges: bool  # at or past the alert line
    crowd_change: float | None  # since the previous recorded day, if it held the candidate
    jury_change: float | None
    reasons: Reasons | None  # None if none are recorded


@dataclass(frozen=True)
class FeedCount:
    id: str
    name: str | None  # None if the feed is no longer configured
    headlines: int


@dataclass(frozen=True)
class DayNews:
    text: str  # as it was recorded
    headlines: int | None  # None, like the rest, if the text has another form
    first: str | None
    last: str | None
    feeds: list[FeedCount]


@dataclass(frozen=True)
class Model:
    juror: str
    model: str
    build: str


@dataclass(frozen=True)
class Kept:
    """What the record of a day says of that day's run."""

    link: str
    also_read: list[str]  # what both jurors read besides the headlines
    pollster: str
    sponsor: str
    poll_published: Date
    poll_age: int  # in days
    prompt_version: str
    models: list[Model]
    headlines: int
    failed_feeds: list[FailedFeed]


@dataclass(frozen=True)
class Day:
    date: Date
    pilot: bool  # before the series, when the jurors read only the news
    starts_series: bool
    mean_gap: float  # in percentage points, ignoring the sign
    diverging: int
    odds: list[Odds]  # the crowd's favourite first
    news: DayNews
    record: Kept | None


@dataclass(frozen=True)
class Candidate:
    """A person who is or was tracked. Each has a page."""

    slug: str
    name: str
    rank: int | None  # by the crowd's odds on the latest day, or None if not recorded then
    leader: bool
    last_recorded: Date
    reading: Reading | None  # None if not recorded on the latest day


@dataclass(frozen=True)
class RunOff:
    a: Score
    b: Score
    pollster: str
    published: Date
    age: int


@dataclass(frozen=True)
class PollRead:
    """The poll that the jurors read on the latest day with a record."""

    read_on: Date
    pollster: str
    sponsor: str
    published: Date
    age: int
    fieldwork: str
    sample: str
    link: str
    scores: list[Score]
    duels: list[RunOff]
    source: str
    source_link: str
    candidacies_checked: Date | None
    panel: int  # how many pollsters' latest polls they read too, which the site does not list
    also_read: list[str]  # what else the jurors were given besides the news


@dataclass(frozen=True)
class Series:
    start: Date | None  # None until a day has a record
    pilot_days: int
    counted_days: int  # of the series, or every recorded day until it has started
    mean_gap: float | None  # over the counted days, in percentage points


@dataclass(frozen=True)
class Site:
    repository: str
    alert_line: float
    series: Series
    days: list[Day]  # the latest first
    candidates: list[Candidate]  # the crowd's favourite first, those no longer recorded last
    poll: PollRead | None
    sources: list[dict[str, str]]


def main(output: Path = DATA, ledger: Path = LEDGER, spec: Path = SPEC) -> None:
    """Write the document to `output`. Damaged data writes nothing."""
    try:
        days = read_snapshots(ledger)
        notes = read_notes(notes_beside(ledger))
        records = read_records(records_beside(ledger))
    except (LedgerError, NotesError, RecordError) as error:
        raise SystemExit(f"The dashboard is not built: {error}") from error
    sources = known_sources(spec.read_text(encoding="utf-8"), FEEDS)
    site = asdict(build(days, notes, sources, records))
    text = json.dumps(site, ensure_ascii=False, indent=1, default=Date.isoformat)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(f"{text}\n".encode())


def build(
    days: list[Snapshot],
    notes: dict[Date, list[JuryReasons]],
    sources: list[Source],
    records: dict[Date, DayRecord],
) -> Site:
    """Return what the site shows. `days` are in the ledger's order, the oldest first."""
    start = series_start(records)
    return Site(
        repository=REPOSITORY,
        alert_line=THRESHOLD,
        series=_series(days, start),
        days=[
            _day(day, previous, notes.get(day.date, []), sources, records.get(day.date), start)
            for previous, day in pairwise([None, *days])
        ][::-1],
        candidates=_candidates(days, records),
        poll=_poll(records[max(records)]) if records else None,
        sources=[{**asdict(source), "site": source.site} for source in sources],
    )


def slug(name: str) -> str:
    """The candidate's address: "Jean-Luc Mélenchon" is at jean-luc-melenchon."""
    return re.sub(r"[^a-z0-9]+", "-", plain(name)).strip("-")


def _series(days: list[Snapshot], start: Date | None) -> Series:
    counted = [day for day in days if start is not None and day.date >= start]
    pilot = len(days) - len(counted)
    counted = counted or days
    return Series(
        start=start,
        pilot_days=pilot,
        counted_days=len(counted),
        mean_gap=fmean(map(mean_gap, counted)) if counted else None,
    )


def _by_crowd(day: Snapshot) -> Sequence[Forecast]:
    return sorted(day.forecasts, key=lambda forecast: forecast.crowd_prob, reverse=True)


def _candidates(days: list[Snapshot], records: dict[Date, DayRecord]) -> list[Candidate]:
    if not days:
        return []
    last = {f.candidate: day.date for day in days for f in day.forecasts if f.candidate != OTHER}
    latest = days[-1]
    now = [f.candidate for f in _by_crowd(latest) if f.candidate != OTHER]
    found = [
        Candidate(
            slug=slug(name),
            name=name,
            rank=rank,
            leader=rank <= LEADERS,
            last_recorded=latest.date,
            reading=read_evidence(name, records.get(latest.date), rank <= LEADERS),
        )
        for rank, name in enumerate(now, 1)
    ]
    return found + [
        Candidate(slug(name), name, None, False, date, None)
        for name, date in last.items()
        if name not in now
    ]


def _day(
    day: Snapshot,
    previous: Snapshot | None,
    notes: list[JuryReasons],
    sources: list[Source],
    record: DayRecord | None,
    start: Date | None,
) -> Day:
    reasons = _reasons(notes, record)
    flagged = {forecast.candidate for forecast in flag_divergences(day.forecasts)}
    jury = jury_changes(day, previous)
    before = {f.candidate: f.crowd_prob for f in previous.forecasts} if previous else {}
    return Day(
        date=day.date,
        pilot=start is None or day.date < start,
        starts_series=day.date == start,
        mean_gap=mean_gap(day),
        diverging=len(flagged),
        odds=[
            Odds(
                name=f.candidate,
                slug=None if f.candidate == OTHER else slug(f.candidate),
                crowd=f.crowd_prob,
                claude=f.ai_claude,
                deepseek=f.ai_deepseek,
                jury=f.ai_avg,
                gap=f.diff,
                diverges=f.candidate in flagged,
                crowd_change=f.crowd_prob - before[f.candidate] if f.candidate in before else None,
                jury_change=jury.get(f.candidate),
                reasons=reasons.get(f.candidate),
            )
            for f in _by_crowd(day)
        ],
        news=_news(day.news_summary, sources),
        record=_kept(record) if record else None,
    )


def _reasons(notes: list[JuryReasons], record: DayRecord | None) -> dict[str, Reasons]:
    """The jurors' reasons by candidate.

    The jury notes hold only those whose odds needed explaining. The day record holds each juror's
    whole answer, so it adds the others.
    """
    found = {}
    if record:
        said = {name: _said(juror) for name, juror in record.jurors.items()}
        for name in dict.fromkeys(name for reasons in said.values() for name in reasons):
            found[name] = Reasons(
                *(said.get(juror, {}).get(name, "") for juror in ("claude", "deepseek"))
            )
    return found | {note.candidate: Reasons(note.claude, note.deepseek) for note in notes}


def _said(juror: JurorRecord) -> dict[str, str]:
    """One juror's reasons, under the rules that its answer was accepted under."""
    try:
        forecasts = [CandidateForecast.model_validate(f) for f in juror.answer["forecasts"]]
    except (KeyError, TypeError, ValidationError):
        return {}  # a record of an answer in another form still shows its odds
    return {forecast.candidate: forecast.reason for forecast in forecasts}


def _news(summary: str, sources: list[Source]) -> DayNews:
    """Say which sources fed the day. A summary in another form is kept as it was recorded."""
    news = read_summary(summary)
    if news is None:
        return DayNews(summary, None, None, None, [])
    names = {source.id: source.name for source in sources}
    feeds = [FeedCount(id, names.get(id), count) for id, count in news.counts]
    return DayNews(summary, news.headlines, *news.published, feeds)


def _kept(record: DayRecord) -> Kept:
    poll = record.evidence.poll
    return Kept(
        link=f"{REPOSITORY}/blob/main/data/days/{record.date}.json",
        also_read=[
            "the latest poll of each pollster" if _panel(record) else "the latest poll",
            "the basic facts of the election",
            *_attention(record),
        ],
        pollster=poll.pollster,
        sponsor=poll.sponsor,
        poll_published=poll.published,
        poll_age=_age(poll.published, record.date),
        prompt_version=record.prompt.version,
        models=[Model(name, juror.model, juror.build) for name, juror in record.jurors.items()],
        headlines=len(record.headlines),
        failed_feeds=record.failed_feeds,
    )


def _poll(record: DayRecord) -> PollRead:
    evidence, poll = record.evidence, record.evidence.poll
    return PollRead(
        read_on=record.date,
        pollster=poll.pollster,
        sponsor=poll.sponsor,
        published=poll.published,
        age=_age(poll.published, record.date),
        fieldwork=poll.fieldwork,
        sample=poll.sample,
        link=poll.link,
        scores=list(poll.scores),
        duels=[_run_off(duel, record.date) for duel in evidence.duels],
        source=evidence.source,
        source_link=evidence.link,
        candidacies_checked=evidence.checked,
        panel=_panel(record),
        also_read=[
            *(["who is running"] if evidence.candidacies else []),
            *(["the calendar of the election"] if evidence.events else []),
            *(["the latest poll of each pollster"] if _panel(record) else []),
            *_attention(record),
        ],
    )


def _run_off(duel: Duel, seen: Date) -> RunOff:
    return RunOff(duel.a, duel.b, duel.pollster, duel.published, _age(duel.published, seen))


def _panel(record: DayRecord) -> int:
    """How many polls of the panel the jurors read. Before prompt version 3 they read none."""
    return 0 if record.attention is None else len(record.evidence.panel)


def _attention(record: DayRecord) -> list[str]:
    """Public attention, if the jurors were told of it: from prompt version 3."""
    if record.attention is None:
        return []
    return ["whose Wikipedia page people read far more than usual"]


def _age(published: Date, seen: Date) -> int:
    return max((seen - published).days, 0)
