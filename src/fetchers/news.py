"""Election headlines for the jury. SPEC.md, "News source", explains the feeds and the filter."""

import html
import logging
import re
import textwrap
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException

from fetchers.http import get_bytes

MAX_AGE = timedelta(days=14)
CLOCK_SKEW = timedelta(hours=1)
MAX_HEADLINES = 60
MAX_PER_SOURCE = 3
MAX_SUMMARY = 300
PARALLEL_READS = 16
ATOM = "{http://www.w3.org/2005/Atom}"

ELECTION = re.compile(
    r"pr[ée]sidentielle|pr[ée]sidentiels|pr[ée]sidentiable|parrainages|intentions de vote"
    r"|primaire de la (?:droite|gauche)"
    r"|presiden(?:tial|cy|cial)|pr[äa]siden(?:tschafts|ten)wahl",
    re.IGNORECASE,
)
FRANCE = re.compile(
    r"\bfran(?:ce|cia|[çc]ais\w*|c[eé]s\w*)\b|\bfrench\b|frankreich|franz[öo]sisch"
    r"|[ée]lys[ée]e|\bel[ií]seo\b",
    re.IGNORECASE,
)

# Wording that ties an item to betting odds or prediction markets. It errs towards dropping:
# a lost headline costs little, a leaked price ruins the crowd-versus-jury comparison.
# Matched against bare words, so hyphens and link slugs need no special handling.
BETTING = re.compile(
    r"""
    \b(?:
        \w*(?:poly\ ?market|kalshi)\w* | metaculus | predictit | manifold\ markets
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
      # German
      | \w*wett(?:en?|et|eten?|anbieter\w*|b[öo]rsen?|b[üu]ros?|m[äa]rkte?n?|quoten?)
      | buchmacher\w* | (?:prognose|vorhersage)(?:m[äa]rkt|b[öo]rse)\w* | quoten?\ von\ \d+
      # Spanish
      | apuestas | apostador\w*
      | mercados?\ (?:de\ predicci[óo]n(?:es)?|predictivos?) | cuotas?\ (?:de|a)\ \d+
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

# Letters that imitate Latin ones and that Unicode normalisation leaves alone: small capitals,
# then the Cyrillic and Greek capitals and small letters that look the same.
LOOKALIKES = str.maketrans(
    "ᴀʙᴄᴅᴇꜰɢʜɪᴊᴋʟᴍɴᴏᴘʀꜱᴛᴜᴠᴡʏᴢ" "АВЕКМНОРСТХІЈЅаеорсухіјѕ" "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧο",
    "abcdefghijklmnoprstuvwyz" "ABEKMHOPCTXIJSaeopcyxijs" "ABEZHIKMNOPTYXo",
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    abroad: bool = False  # covers every country's elections, so items must also mention France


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
    Feed("lo", "https://lutte-ouvriere.org/xml/rss/actualite.xml"),
    Feed("npa", "https://npa-lanticapitaliste.org/rss.xml"),
    Feed("melenchon2027", "https://melenchon2027.fr/feed/"),
    Feed("pcf", "https://www.pcf.fr/rss.xml"),
    Feed("ps", "https://parti-socialiste.fr/feed/"),
    Feed("placepublique", "https://www.place-publique.eu/rss.xml"),
    Feed("modem", "https://www.mouvementdemocrate.fr/rss.xml"),
    Feed("lr", "https://republicains.fr/feed/"),
    Feed("debout", "https://www.debout-la-france.fr/feed/"),
    Feed("patriotes", "https://les-patriotes.fr/feed/"),
    Feed("upr", "https://www.upr.fr/feed/"),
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


def fetch_headlines(now: datetime, get: Callable[[str], bytes] = get_bytes) -> list[Headline]:
    """Return the latest French-election headlines, newest first.

    Items that mention betting odds or prediction markets are left out, so the result is
    safe to show to jurors. No source gives more than `MAX_PER_SOURCE`, and when there are too
    many headlines the busiest sources lose theirs first. A broken feed is logged and skipped;
    `NewsError` means that no feed gave anything usable.
    """
    with ThreadPoolExecutor(PARALLEL_READS) as pool:
        by_feed = list(pool.map(lambda feed: _read(feed, now, get), FEEDS))

    seen: set[str] = set()
    ranked: list[tuple[int, Headline]] = []
    for headlines in by_feed:
        fresh = []
        for headline in sorted(headlines, key=_published, reverse=True):
            if headline.title.casefold() not in seen:
                seen.add(headline.title.casefold())
                fresh.append(headline)
        ranked += enumerate(fresh[:MAX_PER_SOURCE])
    if not ranked:
        raise NewsError("no feed returned a usable election headline")

    # Every source's latest comes before any source's second.
    ranked.sort(key=lambda entry: (entry[0], now - entry[1].published))
    chosen = [headline for _, headline in ranked[:MAX_HEADLINES]]
    return sorted(chosen, key=_published, reverse=True)


def _published(headline: Headline) -> datetime:
    return headline.published


def _read(feed: Feed, now: datetime, get: Callable[[str], bytes]) -> list[Headline]:
    try:
        headlines = _parse(feed, get(feed.url))
    # An encoding that the parser does not know is a LookupError or a ValueError.
    except (OSError, HTTPException, ET.ParseError, LookupError, ValueError) as error:
        logger.warning("skipping feed %s: %s", feed.name, error)
        return []
    return [
        headline
        for headline in headlines
        if now - MAX_AGE <= headline.published <= now + CLOCK_SKEW
    ]


def _parse(feed: Feed, body: bytes) -> list[Headline]:
    root = _parse_xml(body)
    headlines = []
    for item in [*root.iter("item"), *root.iter(f"{ATOM}entry")]:
        if item.tag == "item":
            summary, date = item.findtext("description"), _text_in(item.find("pubDate"))
            title, link = item.findtext("title"), item.findtext("link") or ""
        else:
            summary, date = item.findtext(f"{ATOM}summary"), _text_in(item.find(f"{ATOM}published"))
            title, address = item.findtext(f"{ATOM}title"), item.find(f"{ATOM}link")
            link = "" if address is None else address.get("href", "")
        title, summary, published = _plain_text(title), _plain_text(summary), _parse_date(date)
        # The filter reads the whole summary, including what is cut off below.
        if not title or not published or _quotes_betting(f"{title} {summary}", link):
            continue
        summary = textwrap.shorten(summary, MAX_SUMMARY, placeholder="…")
        text = f"{title} {summary}"
        if ELECTION.search(text) and (not feed.abroad or FRANCE.search(text)):
            headlines.append(Headline(title, summary, feed.name, link, published))
    return headlines


def _parse_xml(body: bytes) -> ET.Element:
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        # Some feeds use a prefix such as "media:" without declaring it.
        return ET.fromstring(re.sub(rb"(</?)\w+:", rb"\1", body))


def _text_in(element: ET.Element | None) -> str:
    """The Conseil constitutionnel wraps its dates in a <time> element."""
    return "" if element is None else "".join(element.itertext())


def _parse_date(text: str) -> datetime | None:
    for parse in (parsedate_to_datetime, datetime.fromisoformat):
        try:
            published = parse(text.strip())
            return published.replace(tzinfo=published.tzinfo or UTC).astimezone(UTC)
        except (ValueError, OverflowError):  # "0001-01-01" overflows when converted to UTC
            continue
    return None


def _quotes_betting(prose: str, link: str) -> bool:
    prose = prose.translate(LOOKALIKES)
    words = re.sub(r"[\W_]+", " ", f"{prose} {link}")
    return bool(BETTING.search(words) or BETTING_IN_PROSE.search(prose))


def _plain_text(markup: str | None) -> str:
    text = markup or ""
    for _ in range(2):  # some feeds escape their markup twice
        text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    # Invisible characters, split accents, styled letters (𝗣𝗼𝗹𝘆) and marks that no letter absorbs
    # (P̲o̲l̲y̲) would hide wording from the filters.
    visible = "".join(char for char in text if unicodedata.category(char) != "Cf")
    folded = unicodedata.normalize("NFKC", visible)
    return " ".join("".join(char for char in folded if not unicodedata.combining(char)).split())
