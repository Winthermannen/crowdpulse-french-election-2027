"""The divergence alert email, sent through Resend. SPEC.md, "Divergence alert", explains it."""

import json
import logging
import os
import urllib.error
import urllib.request
from collections.abc import Sequence
from http.client import HTTPException
from typing import Literal

from pydantic import BaseModel

from mcp_server.divergence import THRESHOLD, Forecast, flag_divergences
from mcp_server.ledger import Snapshot

RESEND_URL = "https://api.resend.com/emails"
USER_AGENT = "divergence-alert/1.0"  # Resend answers 403 to a request without one.

logger = logging.getLogger(__name__)


class AlertError(Exception):
    """The alert is due, but sending it failed or could not be confirmed."""


class AlertResult(BaseModel):
    status: Literal["nothing_flagged", "dry_run", "sent"]
    flagged: list[str]
    email_id: str | None = None


def send_alert(snapshot: Snapshot) -> AlertResult:
    """Send one email covering every flagged candidate, or nothing if there are none.

    The email is only logged unless the environment says DRY_RUN=false, so a missing or
    misspelt setting can never send one.
    """
    flagged = flag_divergences(snapshot.forecasts)
    names = [forecast.candidate for forecast in flagged]
    if not flagged:
        return AlertResult(status="nothing_flagged", flagged=names)

    email = {
        "from": _setting("ALERT_EMAIL_FROM"),
        "to": _setting("ALERT_EMAIL_TO"),
        "subject": _subject(snapshot, flagged),
        "text": _text(snapshot, flagged),
    }
    if _setting("DRY_RUN").lower() != "false":
        logger.info("DRY_RUN, email not sent: %s", json.dumps(email, ensure_ascii=False))
        return AlertResult(status="dry_run", flagged=names)
    email_id = _send(email, idempotency_key=f"divergence-alert/{snapshot.date}")
    return AlertResult(status="sent", flagged=names, email_id=email_id)


def _setting(name: str) -> str:
    return os.environ.get(name, "").strip()


def _subject(snapshot: Snapshot, flagged: Sequence[Forecast]) -> str:
    candidates = "1 candidate" if len(flagged) == 1 else f"{len(flagged)} candidates"
    return f"CrowdPulse {snapshot.date}: jury and crowd diverge on {candidates}"


def _text(snapshot: Snapshot, flagged: Sequence[Forecast]) -> str:
    candidates = "\n".join(
        f"""\
{forecast.candidate}
  Crowd:       {forecast.crowd_prob:.2%}
  AI average:  {forecast.ai_avg:.2%}
  Difference:  {forecast.diff * 100:+.2f} points
  Claude:      {forecast.ai_claude:.2%}
  DeepSeek:    {forecast.ai_deepseek:.2%}
"""
        for forecast in flagged
    )
    dashboard = f"\nDashboard: {url}\n" if (url := _setting("DASHBOARD_URL")) else ""
    return f"""\
{snapshot.question}, {snapshot.date}

The AI jury's average and the crowd differ by {THRESHOLD * 100:g} percentage points or more on:

{candidates}
News summary

{snapshot.news_summary}
{dashboard}"""


def _send(email: dict[str, str], idempotency_key: str) -> str:
    """Send through Resend and return the email's id.

    Resend sends a repeated request with the same key only once within 24 hours.
    """
    api_key = _setting("RESEND_API_KEY")
    settings = {
        "RESEND_API_KEY": api_key,
        "ALERT_EMAIL_FROM": email["from"],
        "ALERT_EMAIL_TO": email["to"],
    }
    if missing := [name for name, value in settings.items() if not value]:
        raise AlertError(f"DRY_RUN is false but these are not set: {', '.join(missing)}")
    if not (api_key.isascii() and api_key.isprintable()):
        # http.client would refuse the header with an error that quotes the key.
        raise AlertError("RESEND_API_KEY contains characters that cannot be part of a key")
    request = urllib.request.Request(
        RESEND_URL,
        data=json.dumps(email).encode(),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "Idempotency-Key": idempotency_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read()
    except urllib.error.HTTPError as error:
        explanation = error.read().decode("utf-8", "replace")
        raise AlertError(f"Resend answered {error.code}: {explanation}") from error
    except (OSError, HTTPException) as error:
        raise AlertError(f"no answer from Resend: {error}") from error
    try:
        return json.loads(body)["id"]
    except (KeyError, TypeError, ValueError) as error:
        raise AlertError(f"unexpected answer, the email may have been sent: {body!r}") from error
