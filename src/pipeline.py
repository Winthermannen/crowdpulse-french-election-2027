"""One day's run: `python -m pipeline`. SPEC.md, "Daily run", explains the order and failures."""

import datetime
import logging
import time
from collections import Counter
from collections.abc import Callable, Sequence
from http.client import HTTPException
from pathlib import Path

from pydantic import ValidationError

from fetchers.news import Headline, NewsError, fetch_headlines
from fetchers.polymarket import PolymarketError, fetch_market_odds
from jury.prompt import LeakError
from jury.runner import JuryError, run_jury
from mcp_server.alert import AlertError, send_alert
from mcp_server.divergence import Forecast
from mcp_server.ledger import (
    LEDGER,
    LedgerError,
    Snapshot,
    append_snapshot,
    is_recorded,
    read_snapshot,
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
    try:
        if is_recorded(ledger, date):
            logger.info("%s is already recorded, so nobody is asked again", date)
        else:
            _record(ledger, now, sleep)
            logger.info("recorded %s", date)
    except (
        PolymarketError,
        NewsError,
        LeakError,
        JuryError,
        LedgerError,
        ValidationError,
        OSError,
        HTTPException,
    ) as error:
        raise SystemExit(f"Failed, and nothing is recorded for {date}: {error}") from error
    try:
        alert = send_alert(read_snapshot(ledger, date))
    except (LedgerError, AlertError) as error:
        raise SystemExit(f"{date} is recorded, but its alert failed: {error}") from error
    logger.info("alert: %s, flagged: %s", alert.status, ", ".join(alert.flagged) or "nobody")


def _record(ledger: Path, now: datetime.datetime, sleep: Callable[[float], None]) -> None:
    candidates = tracked_candidates()
    # The jury costs money, so it comes after the requests that can fail for free.
    odds = fetch_market_odds(candidates)
    headlines = fetch_headlines(now)
    jury = run_jury(candidates, headlines, sleep)  # never give it the odds
    snapshot = Snapshot(
        date=now.date(),
        market_id=odds.market_id,
        question=odds.question,
        news_summary=_summarise(headlines),
        forecasts=[
            Forecast(**forecast.model_dump(), crowd_prob=odds.probabilities[forecast.candidate])
            for forecast in jury
        ],
    )
    append_snapshot(ledger, snapshot, candidates)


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
