"""One day's run: `python -m pipeline`. SPEC.md, "Daily run", explains the order and failures."""

import datetime
import json
import logging
import time
from collections import Counter
from collections.abc import Callable, Sequence
from http.client import HTTPException
from pathlib import Path
from typing import NamedTuple

from pydantic import ValidationError

from fetchers.attention import fetch_attention
from fetchers.evidence import EvidenceError
from fetchers.news import Headline, NewsError, read_news
from fetchers.polls import fetch_evidence
from fetchers.polymarket import PolymarketError, fetch_market_odds
from jury.briefing import Briefing
from jury.forecast import JuryReasons
from jury.prompt import PROMPT_VERSION, LeakError, template_hash
from jury.runner import JuryError, run_jury
from mcp_server.alert import AlertError, send_alert
from mcp_server.day_record import (
    DayRecord,
    HeadlineLink,
    JurorRecord,
    PromptUsed,
    RecordError,
    read_records,
    records_beside,
    write_record,
)
from mcp_server.divergence import Forecast
from mcp_server.jury_notes import NotesError, append_notes, notes_beside, read_notes, to_explain
from mcp_server.ledger import (
    LEDGER,
    LedgerError,
    Snapshot,
    append_snapshot,
    is_recorded,
    read_snapshot,
    read_snapshots,
    tracked_candidates,
)

logger = logging.getLogger(__name__)


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def main(
    ledger: Path = LEDGER,
    clock: Callable[[], datetime.datetime] = _utc_now,
    sleep: Callable[[float], None] = time.sleep,
) -> None:
    """Record today's snapshot, unless it is already recorded, and send its divergence alert.

    A failure exits with a message that says whether the day is recorded.
    """
    now = clock()
    date = now.date()
    recorded: Recorded | None = None
    try:
        if is_recorded(ledger, date):
            logger.info("%s is already recorded, so nobody is asked again", date)
        else:
            recorded = _record(ledger, now, sleep)
            logger.info("recorded %s", date)
    except (
        PolymarketError,
        NewsError,
        EvidenceError,
        LeakError,
        JuryError,
        LedgerError,
        NotesError,
        RecordError,
        ValidationError,
        OSError,
        HTTPException,
    ) as error:
        raise SystemExit(f"Failed, and nothing is recorded for {date}: {error}") from error
    failures = []
    if recorded is not None:
        try:
            write_record(records_beside(ledger), recorded.day)
        except (RecordError, OSError) as error:
            failures.append(f"its day record is not: {error}")
        try:
            _record_reasons(ledger, date, recorded.reasons)
        except (LedgerError, NotesError, OSError) as error:
            failures.append(f"its reasons are not: {error}")
    try:
        alert = send_alert(read_snapshot(ledger, date))
        logger.info("alert: %s, flagged: %s", alert.status, ", ".join(alert.flagged) or "nobody")
    except (LedgerError, AlertError) as error:
        failures.append(f"its alert failed: {error}")
    if failures:
        raise SystemExit(f"{date} is recorded, but {'; '.join(failures)}")


class Recorded(NamedTuple):
    """What a run adds to the files beside the ledger."""

    reasons: list[JuryReasons]
    day: DayRecord


def _record(ledger: Path, now: datetime.datetime, sleep: Callable[[float], None]) -> Recorded:
    """Record the snapshot and return what else is kept: the jurors' reasons and the day record."""
    candidates = tracked_candidates()
    # A damaged file could not take what is added later.
    read_notes(notes_beside(ledger))
    read_records(records_beside(ledger))
    # The jury costs money, so it comes after the requests that can fail for free.
    odds = fetch_market_odds(candidates)
    news = read_news(now, candidates=candidates)
    # It never fails the day: what could not be read is named in the briefing and the record.
    attention = fetch_attention(now, candidates=candidates, sleep=sleep)
    briefing = Briefing(now.date(), news.headlines, fetch_evidence(now), attention)
    verdict = run_jury(candidates, briefing, sleep)  # never give it the odds
    # Built before the ledger changes, so that a record that cannot be built records nothing.
    day = DayRecord(
        date=now.date(),
        prompt=PromptUsed(version=PROMPT_VERSION, sha256=template_hash()),
        evidence=briefing.evidence,
        headlines=[
            HeadlineLink(source=h.source, link=h.link, published=h.published)
            for h in briefing.headlines
        ],
        failed_feeds=news.failed,
        attention=attention,
        jurors={
            name: JurorRecord(model=reply.model, build=reply.build, answer=json.loads(reply.text))
            for name, reply in verdict.replies.items()
        },
    )
    snapshot = Snapshot(
        date=now.date(),
        market_id=odds.market_id,
        question=odds.question,
        news_summary=_summarise(briefing.headlines),
        forecasts=[
            Forecast(**forecast.model_dump(), crowd_prob=odds.probabilities[forecast.candidate])
            for forecast in verdict.forecasts
        ],
    )
    append_snapshot(ledger, snapshot, candidates)
    return Recorded(verdict.reasons, day)


def _record_reasons(ledger: Path, date: datetime.date, reasons: Sequence[JuryReasons]) -> None:
    """Keep the reasons for the candidates whose odds need one that day."""
    *earlier, day = [day for day in read_snapshots(ledger) if day.date <= date]
    explained = to_explain(day, earlier[-1] if earlier else None)
    given = {reason.candidate: reason for reason in reasons}
    append_notes(notes_beside(ledger), date, [given[name] for name in explained])


def _summarise(headlines: Sequence[Headline]) -> str:
    """Describe the news without quoting it: the outlets keep the copyright in their texts."""
    sources = Counter(headline.source for headline in headlines)
    dates = [headline.published.date() for headline in headlines]
    counts = ", ".join(f"{name} {count}" for name, count in sorted(sources.items()))
    return (
        f"{len(headlines)} election headlines from {len(sources)} sources, "
        f"published {min(dates)} to {max(dates)}: {counts}"
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
