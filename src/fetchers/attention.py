"""Public attention: who French Wikipedia readers looked up far more than usual this week.

SPEC.md, "Public attention", explains why this is the only public-mood source, what the flag
means and why the jurors never see a count.
"""

import json
import logging
import os
import statistics
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from http.client import HTTPException
from urllib.parse import quote

from fetchers.http import USER_AGENT, get_bytes

URL = (
    "https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/fr.wikipedia/all-access/user/"
    "{article}/daily/{start}/{end}"
)  # "user" leaves out the traffic that Wikimedia identifies as bots
CONTACT = "WIKIMEDIA_CONTACT"  # optional: an address that Wikimedia can write to, unset by default
WEEK = 7
USUAL_WEEKS = 8  # the usual week is the median of this many weeks
FLAG_AT = 2.0  # views this many times the usual week, or more, are flagged
# The latest day can be up to 3 days behind, so the window starts well before it is needed.
LOOKBACK = timedelta(days=WEEK * (USUAL_WEEKS + 1) + 7)
# A client without contact details gets 10 requests a minute, and half a second apart gave a 429.
PACE = 8  # seconds between two requests

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Flagged:
    name: str
    times: float  # how many times the usual week the last 7 days were, rounded


@dataclass(frozen=True)
class Attention:
    """Who was looked up at least twice as much as usual. No raw count can be read from it."""

    flagged: tuple[Flagged, ...] = ()
    unread: tuple[str, ...] = ()  # the names whose page views could not be read today


def get_wikimedia(url: str) -> bytes:
    """Read a page, as the generic client name, plus contact details if they are set."""
    contact = os.environ.get(CONTACT, "").strip()
    return get_bytes(url, f"{USER_AGENT} ({contact})" if contact else USER_AGENT)


def fetch_attention(
    now: datetime,
    get: Callable[[str], bytes] = get_wikimedia,
    candidates: Sequence[str] = (),
    *,
    sleep: Callable[[float], None] = time.sleep,
) -> Attention:
    """Say which of the `candidates` French Wikipedia readers looked up at least twice as much.

    A name is flagged if its page was read in the last 7 days at least twice as much as in its
    usual week: the median of the 8 weeks before. The window ends on the latest day that any page
    has. Only the flag and the ratio come back, never a count. A page that cannot be read is named
    in `unread`, and it is never an error: the day goes on without it.
    """
    names = [name for name in candidates if " " in name]  # "Other" is nobody in particular
    series: dict[str, dict[date, int]] = {}
    unread = []
    for number, name in enumerate(names):
        if number:
            sleep(PACE)
        try:
            series[name] = _read(get, name, now.date())
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
            logger.warning("no page views for %s: %r", name, error)
            unread.append(name)
    if not series:
        return Attention(unread=tuple(unread))
    end = max(max(days) for days in series.values())
    flagged = [
        Flagged(name, times)
        for name in names
        if name in series and (times := _times(series[name], end)) is not None
    ]
    return Attention(tuple(flagged), tuple(unread))


def _read(get: Callable[[str], bytes], name: str, today: date) -> dict[date, int]:
    article = quote(name.replace(" ", "_"), safe="")
    url = URL.format(
        article=article,
        start=f"{today - LOOKBACK:%Y%m%d}",
        end=f"{today - timedelta(days=1):%Y%m%d}",
    )
    views = {
        datetime.strptime(item["timestamp"], "%Y%m%d%H").date(): int(item["views"])
        for item in json.loads(get(url))["items"]
    }
    if not views:
        raise ValueError("no days")
    return views


def _times(views: dict[date, int], end: date) -> float | None:
    """Return how many times the usual week the last 7 days were, if that is at least twice."""

    def week(number: int) -> int:  # a day without a count had no views
        return sum(views.get(end - timedelta(days=WEEK * number + day), 0) for day in range(WEEK))

    usual = statistics.median(week(number) for number in range(1, USUAL_WEEKS + 1))
    if usual <= 0 or week(0) < FLAG_AT * usual:
        return None
    ratio = week(0) / usual
    return float(round(ratio) if ratio >= 10 else round(ratio, 1))
