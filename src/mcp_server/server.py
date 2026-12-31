"""The CrowdPulse MCP server. SPEC.md, "MCP server", lists the tools and how to run it."""

import datetime
from collections.abc import Callable
from pathlib import Path
from typing import Literal

from fastmcp import FastMCP
from pydantic import BaseModel

from fetchers.news import Headline, fetch_headlines
from fetchers.polymarket import MarketOdds, fetch_market_odds
from mcp_server.alert import AlertResult, send_alert
from mcp_server.divergence import Forecast
from mcp_server.ledger import (
    LEDGER,
    Snapshot,
    Text,
    append_snapshot,
    read_snapshot,
    tracked_candidates,
)


class RecordResult(BaseModel):
    date: datetime.date
    status: Literal["recorded", "already_recorded"]
    rows_added: int


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def create_server(
    ledger: Path = LEDGER,
    clock: Callable[[], datetime.datetime] = _utc_now,
) -> FastMCP:
    """Build the server. Tests pass their own ledger and clock."""
    candidates = tracked_candidates()
    mcp = FastMCP("CrowdPulse")

    @mcp.tool(annotations={"readOnlyHint": True})
    def get_market_odds() -> MarketOdds:
        """Read each tracked candidate's probability of winning from Polymarket.

        Never show the result to a juror.
        """
        return fetch_market_odds(candidates)

    @mcp.tool(annotations={"readOnlyHint": True})
    def get_news() -> list[Headline]:
        """Read the latest French election headlines, without any that mention betting odds.

        An item counts if it is about the election or names a tracked candidate.
        """
        return fetch_headlines(clock(), candidates=candidates)

    # On the event loop, two simultaneous calls to this server cannot both find the date
    # unrecorded.
    @mcp.tool(
        run_in_thread=False,
        annotations={"destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    )
    def record_snapshot(
        date: datetime.date,
        market_id: str,
        question: Text,
        news_summary: Text,
        forecasts: list[Forecast],
    ) -> RecordResult:
        """Append one day's forecasts, one per tracked candidate, to the ledger.

        A date that is already recorded is skipped and keeps its first forecasts.
        """
        snapshot = Snapshot(
            date=date,
            market_id=market_id,
            question=question,
            news_summary=news_summary,
            forecasts=forecasts,
        )
        added = append_snapshot(ledger, snapshot, candidates)
        status = "recorded" if added else "already_recorded"
        return RecordResult(date=date, status=status, rows_added=added)

    @mcp.tool(annotations={"destructiveHint": False})
    def send_divergence_alert(date: datetime.date) -> AlertResult:
        """Email the candidates on which jury and crowd diverge, as recorded for `date`.

        Sends a real email, unless nothing is flagged or the server runs with DRY_RUN on.
        """
        return send_alert(read_snapshot(ledger, date))

    return mcp
