"""Election headlines for the jury. SPEC.md, "News source", explains the feeds and the filter."""

import html
import logging
import re
import textwrap
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException

from fetchers.betting import mentions_betting
from fetchers.http import get_bytes

MAX_AGE = timedelta(days=14)
CLOCK_SKEW = timedelta(hours=1)
MAX_HEADLINES = 40
MAX_PER_SOURCE = 3
MAX_PER_CAMPAIGN = 1  # a party or a campaign writes about its own candidate
MAX_SUMMARY = 300
PARALLEL_READS = 16
HIDDEN = {"Cf", "Mn", "Me"}  # Unicode categories: format characters and combining marks
ATOM = "{http://www.w3.org/2005/Atom}"

ELECTION = re.compile(
    r"pr[ée]sidentielle|pr[ée]sidentiels|pr[ée]sidentiable|parrainages|intentions de vote"
    r"|primaire (?:(?:de la|à|de) (?:droite|gauche)|socialiste|écologiste|souverainiste)"
    r"|sondage.{0,100}\btour\b|\btour\b.{0,100}sondage"
    r"|[ée]lys[ée]e.{0,40}\b2027|\b2027.{0,40}[ée]lys[ée]e"
    r"|presiden(?:tial|cy|cial)|pr[äa]siden(?:tschafts|ten)wahl",
    re.IGNORECASE,
)
FRANCE = re.compile(
    r"\bfran(?:ce|cia|[çc]ais\w*|c[eé]s\w*)\b|\bfrench\b|frankreich|franz[öo]sisch"
    r"|[ée]lys[ée]e|\bel[ií]seo\b",
    re.IGNORECASE,
)
# The models on the AI jury. Claude is also a first name, so it counts only beside a mention of AI.
JUROR = re.compile(r"\b(?:deepseek|gemini|anthropic)\b", re.IGNORECASE)
CLAUDE = re.compile(r"\bclaude\b", re.IGNORECASE)
AI = re.compile(  # "ai" in lowercase is a French verb
    r"\b(?:IA|AI|KI|(?i:chatgpt|chatbots?|intelligence artificielle|artificial intelligence"
    r"|künstliche intelligenz|inteligencia artificial))\b"
)

# A surname that is also a common first name counts only beside the first name.
AMBIGUOUS_SURNAMES = {"philippe"}
MAX_ERROR = 200

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    abroad: bool = False  # covers every country's elections, so items must also mention France
    campaign: bool = False  # a party or a campaign, which gives the fewest places

    @property
    def limit(self) -> int:
        return MAX_PER_CAMPAIGN if self.campaign else MAX_PER_SOURCE


class NewsError(Exception):
    """No usable headlines."""


# SPEC.md, "Which sources may be read", holds the rule for adding a feed, and each one's label.
FEEDS = (
    # National press and broadcasters
    Feed("lacroix", "https://www.la-croix.com/rss"),
    Feed("telos", "https://www.telos-eu.com/fr/rss.xml"),
    Feed("theconversation", "https://theconversation.com/fr/politique/articles.atom"),
    Feed("politis", "https://www.politis.fr/flux-rss/"),
    Feed("mediapart", "https://www.mediapart.fr/articles/feed"),
    Feed("regards", "https://regards.fr/feed/"),
    Feed("blast", "https://api.blast-info.fr/rss_articles.xml"),
    Feed("streetpress", "https://www.streetpress.com/rss.xml"),
    Feed("economiematin", "https://www.economiematin.fr/feed"),
    Feed("conflits", "https://www.revueconflits.com/feed/"),
    Feed("lincorrect", "https://lincorrect.org/feed/"),
    Feed("tvlibertes", "https://tvl.fr/feed"),
    Feed("lcp", "https://lcp.fr/rss.xml"),
    Feed("publicsenat", "https://www.publicsenat.fr/feed"),
    # Regions
    Feed("rue89strasbourg", "https://www.rue89strasbourg.com/feed"),
    Feed("rue89lyon", "https://www.rue89lyon.fr/feed/"),
    Feed("rue89bordeaux", "https://rue89bordeaux.com/feed/"),
    Feed("placegrenet", "https://www.placegrenet.fr/feed"),
    Feed("tahitiinfos", "https://www.tahiti-infos.com/xml/syndication.rss"),
    # Abroad
    Feed("ukrinform", "https://www.ukrinform.fr/rss/block-lastnews", abroad=True),
    Feed("rts", "https://www.rts.ch/info/monde/?format=rss/news", abroad=True),
    Feed("tagesschau", "https://www.tagesschau.de/ausland/europa/index~rss2.xml", abroad=True),
    Feed("eldiario", "https://www.eldiario.es/rss/internacional/", abroad=True),
    Feed("theconversation_en", "https://theconversation.com/global/articles.atom", abroad=True),
    Feed("globalvoices", "https://globalvoices.org/feed/", abroad=True),
    Feed("socialeurope", "https://www.socialeurope.eu/feed", abroad=True),
    Feed("brusselssignal", "https://brusselssignal.eu/feed/", abroad=True),
    Feed("kyivindependent", "https://kyivindependent.com/news-archive/rss/", abroad=True),
    # Institutions
    Feed("conseilconstitutionnel", "https://www.conseil-constitutionnel.fr/flux/rss.xml"),
    Feed("senat", "https://www.senat.fr/rss/presse.xml"),
    Feed("assemblee", "https://www.assemblee-nationale.fr/dyn/rss/communiques-de-presse.xml"),
    # Parties and campaigns
    Feed("lo", "https://lutte-ouvriere.org/xml/rss/actualite.xml", campaign=True),
    Feed("npa", "https://npa-lanticapitaliste.org/rss.xml", campaign=True),
    Feed("melenchon2027", "https://melenchon2027.fr/feed/", campaign=True),
    Feed("pcf", "https://www.pcf.fr/rss.xml", campaign=True),
    Feed("ps", "https://parti-socialiste.fr/feed/", campaign=True),
    Feed("placepublique", "https://www.place-publique.eu/rss.xml", campaign=True),
    Feed("modem", "https://www.mouvementdemocrate.fr/rss.xml", campaign=True),
    Feed("lr", "https://republicains.fr/feed/", campaign=True),
    Feed("debout", "https://www.debout-la-france.fr/feed/", campaign=True),
    Feed("patriotes", "https://les-patriotes.fr/feed/", campaign=True),
    Feed("upr", "https://www.upr.fr/feed/", campaign=True),
    # Polling institutes and research
    Feed("elabe", "https://elabe.fr/feed/"),
    Feed("cluster17", "https://cluster17.com/feed/"),
    Feed("opinionway", "https://www.opinion-way.com/fr/feed/"),
    Feed("terranova", "https://tnova.fr/feed/"),
)


@dataclass(frozen=True)
class Headline:
    title: str
    summary: str
    source: str
    link: str
    published: datetime


@dataclass(frozen=True)
class FailedFeed:
    """A feed that could not be read, which is not the same as one with nothing to say."""

    feed: str
    error: str


@dataclass(frozen=True)
class News:
    headlines: list[Headline]
    failed: list[FailedFeed]


def could_anchor(headline: Headline) -> bool:
    """Say whether the headline could show a juror betting odds or another juror's forecast."""
    return could_anchor_text(f"{headline.title} {headline.summary}", headline.link)


def could_anchor_text(text: str, markup: str) -> bool:
    """Say whether wording that a juror would read could show it betting odds or a juror's forecast.

    `markup` is everything else that came with the text, such as its link.
    """
    return mentions_betting(text, markup) or _names_a_juror(f"{text} {markup}")


def _names_a_juror(text: str) -> bool:
    return bool(JUROR.search(text) or (CLAUDE.search(text) and AI.search(text)))


def fetch_headlines(
    now: datetime, get: Callable[[str], bytes] = get_bytes, candidates: Sequence[str] = ()
) -> list[Headline]:
    """Return the latest French-election headlines, newest first. See `read_news`."""
    return read_news(now, get, candidates).headlines


def read_news(
    now: datetime, get: Callable[[str], bytes] = get_bytes, candidates: Sequence[str] = ()
) -> News:
    """Return the latest French-election headlines, newest first, and the feeds that failed.

    An item counts if it is about the election or names one of the `candidates`. Items that
    mention betting odds, prediction markets or a juror's model are left out, so the result is
    safe to show to jurors. No source gives more than `MAX_PER_SOURCE`, and a party or a campaign
    no more than `MAX_PER_CAMPAIGN`. Items that name a candidate take a source's slots first, and
    when there are too many headlines the busiest sources lose theirs first. A broken feed is
    logged, skipped and returned in `failed`;
    `NewsError` means that no feed gave anything usable.
    """
    names = _names_pattern(candidates)
    with ThreadPoolExecutor(PARALLEL_READS) as pool:
        by_feed = list(pool.map(lambda feed: _read(feed, now, get, names), FEEDS))

    seen: set[str] = set()
    ranked: list[tuple[int, bool, Headline]] = []
    for feed, (headlines, _) in zip(FEEDS, by_feed, strict=True):
        kept = 0
        for headline in sorted(
            headlines, key=lambda h: (not _names(h, names), -h.published.timestamp())
        ):
            if kept < feed.limit and headline.title.casefold() not in seen:
                seen.add(headline.title.casefold())
                ranked.append((kept, not _names(headline, names), headline))
                kept += 1
    if not ranked:
        raise NewsError("no feed returned a usable election headline")

    # Every source's best comes before any source's second, and a headline that names a
    # candidate before one that does not.
    ranked.sort(key=lambda entry: (entry[0], entry[1], now - entry[2].published))
    chosen = [headline for _, _, headline in ranked[:MAX_HEADLINES]]
    failed = [failure for _, failure in by_feed if failure]
    return News(sorted(chosen, key=_published, reverse=True), failed)


def _names_pattern(candidates: Sequence[str]) -> re.Pattern[str] | None:
    """Match a tracked candidate by full name or surname, ignoring case and accents."""
    forms = set()
    for candidate in candidates:
        first, _, surname = candidate.partition(" ")
        if not surname:  # "Other" is nobody in particular
            continue
        forms.add(candidate)
        surname = surname.removeprefix("de ")
        if surname.casefold() not in AMBIGUOUS_SURNAMES:
            forms.add(surname)
    if not forms:
        return None
    alternatives = "|".join(re.escape(_unaccented(form)) for form in sorted(forms))
    return re.compile(rf"\b(?:{alternatives})\b")


def _unaccented(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().casefold()


def _names(headline: Headline, names: re.Pattern[str] | None) -> bool:
    return bool(names and names.search(_unaccented(f"{headline.title} {headline.summary}")))


def _published(headline: Headline) -> datetime:
    return headline.published


def _read(
    feed: Feed, now: datetime, get: Callable[[str], bytes], names: re.Pattern[str] | None
) -> tuple[list[Headline], FailedFeed | None]:
    try:
        headlines = _parse(feed, get(feed.url), names)
    # An encoding that the parser does not know is a LookupError or a ValueError.
    except (OSError, HTTPException, ET.ParseError, LookupError, ValueError) as error:
        logger.warning("skipping feed %s: %s", feed.name, error)
        reason = textwrap.shorten(" ".join(str(error).split()) or type(error).__name__, MAX_ERROR)
        return [], FailedFeed(feed.name, reason)
    return [
        headline
        for headline in headlines
        if now - MAX_AGE <= headline.published <= now + CLOCK_SKEW
    ], None


def _parse(feed: Feed, body: bytes, names: re.Pattern[str] | None) -> list[Headline]:
    root = _parse_xml(body)
    items = [_rss_fields(item) for item in root.iter("item")]
    items += [_atom_fields(entry) for entry in root.iter(f"{ATOM}entry")]

    headlines = []
    for raw_title, raw_summary, link, date in items:
        title, summary = _plain_text(raw_title), _plain_text(raw_summary)
        published = _parse_date(date)
        # The filter reads the whole summary, including what is cut off below.
        markup = f"{raw_title} {raw_summary} {link}"
        if not title or not published or mentions_betting(f"{title} {summary}", markup):
            continue
        if _names_a_juror(f"{title} {summary}"):
            continue
        summary = textwrap.shorten(summary, MAX_SUMMARY, placeholder="…")
        text = f"{title} {summary}"
        headline = Headline(title, summary, feed.name, link, published)
        # Shortening can turn a harmless phrase into betting talk: "cote de popularité" into "cote".
        if (
            (ELECTION.search(text) or _names(headline, names))
            and (not feed.abroad or FRANCE.search(text))
            and not could_anchor(headline)
        ):
            headlines.append(headline)
    return headlines


def _rss_fields(item: ET.Element) -> tuple[str, str, str, str]:
    """Return an item's title, summary, link and date as the feed wrote them."""
    title, summary, link = (item.findtext(tag) or "" for tag in ("title", "description", "link"))
    # The Conseil constitutionnel wraps its dates in a <time> element.
    date = "".join(text for element in item.findall("pubDate") for text in element.itertext())
    return title, summary, link, date


def _atom_fields(entry: ET.Element) -> tuple[str, str, str, str]:
    """Return an entry's title, summary, link and date as the feed wrote them."""
    title, summary, date = (
        entry.findtext(f"{ATOM}{tag}") or "" for tag in ("title", "summary", "published")
    )
    link = entry.find(f"{ATOM}link")
    return title, summary, "" if link is None else link.get("href", ""), date


def _parse_xml(body: bytes) -> ET.Element:
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        # Some feeds use a prefix such as "media:" without declaring it.
        return ET.fromstring(re.sub(rb"(</?)\w+:", rb"\1", body))


def _parse_date(text: str) -> datetime | None:
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            published = parse(text.strip())
            return published.replace(tzinfo=published.tzinfo or UTC).astimezone(UTC)
        except (ValueError, OverflowError):  # "0001-01-01" overflows when converted to UTC
            continue
    return None


def _plain_text(markup: str) -> str:
    text = markup
    for _ in range(2):  # some feeds escape their markup twice
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    # Styled letters (𝗣𝗼𝗹𝘆), invisible characters and marks that no letter absorbs (P̲o̲l̲y̲) would
    # hide wording from the filters.
    plain = unicodedata.normalize("NFKC", "".join(map(_detach, text)))
    return " ".join("".join(c for c in plain if unicodedata.category(c) not in HIDDEN).split())


def _detach(char: str) -> str:
    """Put a space before ™ and footnote digits, which would become part of the word."""
    raised = unicodedata.decomposition(char).startswith("<super>")
    return f" {char}" if raised and not char.isalpha() else char
