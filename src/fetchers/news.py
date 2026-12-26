"""Election headlines for the jury. SPEC.md, "News source", explains the feeds and the filter."""

import html
import logging
import re
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException

from fetchers.http import get_bytes

MAX_AGE = timedelta(days=7)
CLOCK_SKEW = timedelta(hours=1)
MAX_HEADLINES = 30

ELECTION = re.compile(r"pr[ée]sidentielle", re.IGNORECASE)

# Wording that ties an item to betting odds or prediction markets. It errs towards dropping:
# a lost headline costs little, a leaked price ruins the crowd-versus-jury comparison.
# Matched against bare words, so hyphens and link slugs need no special handling.
BETTING = re.compile(
    r"""
    \b(?:
        \w*(?:polymarket|kalshi)\w* | metaculus | predictit | manifold\ markets
      | betfair | betclic | winamax | unibet | bwin | bet365 | zebet | netbet
      | parions\ ?sport | oddschecker | smarkets | ladbrokes | paddy\ power | william\ hill
      | bookmak(?:er|eur)s? | bookies?
      | pari(?:e|es|ent|er|ez|ait|aient|ant|é|és|ée|ées|eurs?|euses?)
      | paris\ (?:en\ ligne | politiques? | sportifs?)
      | (?:sites?|plateformes?|march[ée]s?)\ de\ paris
      | march[ée]s?\ pr[ée]dictifs?
      | (?:sites?|plateformes?|march[ée]s?)\ de\ pr[ée]dictions?
      | mis(?:e|es|ent|er|ant|é|és|ée|ées)\ (?!en\b|à\b|au\b|aux\b)
        (?:\w+\ ){0,4}(?:argent|euros?|dollars?|millions?)
      | prediction\ (?:markets?|sites?|platforms?)
      | odds | bets? | betting | bettors? | wager\w* | punters? | gambl\w+
      | \d+\ (?:contre|to)\ (?:1|un|one)
    )\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
# Needs the accents, capitals and punctuation that a link slug loses: "cote" is not "côte",
# and "paris" (bets) is not "Paris".
BETTING_IN_PROSE = re.compile(
    r"""
    \bcotes?\b(?!\ (?:de\ (?:popularité|confiance|sympathie)|d['’](?:avenir|amour|opinions?)))
    | \bcotée?s?\ à\ \d
    | \bà\ \d+/\d+\b
    | \b(?-i:paris)\b
    """,
    re.IGNORECASE | re.VERBOSE,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    dedicated: bool = False  # carries only election news, so items need no topic check


class NewsError(Exception):
    """No usable headlines."""


FEEDS = (
    Feed("franceinfo", "https://www.franceinfo.fr/elections/presidentielle.rss", dedicated=True),
    Feed("france24", "https://www.france24.com/fr/france/rss"),
    Feed("rfi", "https://www.rfi.fr/fr/france/rss"),
    Feed("publicsenat", "https://www.publicsenat.fr/feed"),
)


@dataclass(frozen=True)
class Headline:
    title: str
    summary: str
    source: str
    link: str
    published: datetime


def fetch_headlines(now: datetime, get: Callable[[str], bytes] = get_bytes) -> list[Headline]:
    """Return the latest French-election headlines, newest first.

    Items that mention betting odds or prediction markets are left out, so the result is
    safe to show to jurors. A broken feed is logged and skipped; `NewsError` means that no
    feed gave anything usable.
    """
    found: dict[str, Headline] = {}
    for feed in FEEDS:
        try:
            headlines = _parse(feed, get(feed.url))
        except (OSError, HTTPException, ET.ParseError) as error:
            logger.warning("skipping feed %s: %s", feed.name, error)
            continue
        for headline in headlines:
            is_recent = now - MAX_AGE <= headline.published <= now + CLOCK_SKEW
            if is_recent and not _quotes_betting(headline):
                found.setdefault(headline.title.casefold(), headline)
    if not found:
        raise NewsError("no feed returned a usable election headline")
    latest = sorted(found.values(), key=lambda headline: headline.published, reverse=True)
    return latest[:MAX_HEADLINES]


def _parse(feed: Feed, body: bytes) -> list[Headline]:
    headlines = []
    for item in ET.fromstring(body).iter("item"):
        title = _plain_text(item.findtext("title"))
        summary = _plain_text(item.findtext("description"))
        published = _parse_date(item.findtext("pubDate"))
        on_topic = feed.dedicated or ELECTION.search(f"{title} {summary}")
        if title and published and on_topic:
            link = item.findtext("link") or ""
            headlines.append(Headline(title, summary, feed.name, link, published))
    return headlines


def _parse_date(text: str | None) -> datetime | None:
    try:
        published = parsedate_to_datetime(text or "")
    except ValueError:
        return None
    return published.replace(tzinfo=published.tzinfo or UTC).astimezone(UTC)


def _quotes_betting(headline: Headline) -> bool:
    text = f"{headline.title} {headline.summary}"
    words = re.sub(r"[\W_]+", " ", f"{text} {headline.link}")
    return bool(BETTING.search(words) or BETTING_IN_PROSE.search(text))


def _plain_text(markup: str | None) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", markup or ""))
    # Invisible characters and split accents would hide wording from the filters.
    visible = "".join(char for char in text if unicodedata.category(char) != "Cf")
    return " ".join(unicodedata.normalize("NFC", visible).split())
