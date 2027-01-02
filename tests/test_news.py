import json
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from html import escape
from pathlib import Path
from urllib.error import HTTPError
from urllib.robotparser import RobotFileParser

import pytest

from fetchers.http import USER_AGENT, get_bytes
from fetchers.news import FEEDS, MAX_HEADLINES, NewsError, fetch_headlines, read_news

FIXTURES = Path(__file__).parent / "fixtures/news"
NOW = datetime(2026, 12, 26, 18, tzinfo=UTC)
CANDIDATES = json.loads((Path(__file__).parent.parent / "data/candidates.json").read_text())[
    "candidates"
]
RECORDED = {feed.url: (FIXTURES / f"{feed.name}.xml").read_bytes() for feed in FEEDS}


def recorded_feeds(url):
    return RECORDED[url]


def feed_of(*items):
    """A `get` that serves the same (title, summary, link, date) items from every feed."""
    body = "".join(
        f"<item><title>{escape(title)}</title><description>{escape(summary)}</description>"
        f"<link>{escape(link)}</link><pubDate>{date}</pubDate></item>"
        for title, summary, link, date in items
    )
    return lambda url: f"<rss><channel>{body}</channel></rss>".encode()


def item(title, summary="", link=None, date="Sat, 26 Dec 2026 08:00:00 GMT"):
    return (title, summary, link or f"https://news.example/{abs(hash(title))}", date)


def titles(get):
    return [headline.title for headline in fetch_headlines(NOW, get=get)]


def from_one(name, *items):
    """A `get` that serves these items from the named feed and nothing from the others."""
    feeds = {feed.url: feed_of() for feed in FEEDS}
    feeds[next(feed.url for feed in FEEDS if feed.name == name)] = feed_of(*items)
    return lambda url: feeds[url](url)


def test_the_spec_lists_every_feed():
    spec = (Path(__file__).parent.parent / "SPEC.md").read_text()
    listed = re.findall(r"^\| `(\w+)`: .* \| `(https:\S+)` \|$", spec, flags=re.MULTILINE)

    assert listed == [(feed.name, feed.url) for feed in FEEDS]


def test_recorded_feeds_give_the_latest_headlines_newest_first(caplog):
    headlines = fetch_headlines(NOW, get=recorded_feeds)

    assert not caplog.records
    dates = [headline.published for headline in headlines]
    assert dates == sorted(dates, reverse=True)
    # Press, broadcaster, region, abroad, party and pollster.
    assert {"blast", "lacroix", "lcp", "tahitiinfos", "tagesschau", "lo", "elabe"} <= {
        headline.source for headline in headlines
    }


@pytest.mark.parametrize("feed", FEEDS, ids=lambda feed: feed.name)
def test_every_recorded_feed_can_be_read(feed):
    """Most feeds have no election item on a given day, so this puts the election in each title."""
    body = (FIXTURES / f"{feed.name}.xml").read_bytes()
    first_title = rb"(<(?:item|entry)\b.*?<title[^>]*>)"
    body = re.sub(first_title, rb"\1Presidentielle France ", body, flags=re.DOTALL)
    others = feed_of()

    def sources(now):
        try:
            headlines = fetch_headlines(now, lambda url: body if url == feed.url else others(url))
            return {headline.source for headline in headlines}
        except NewsError:
            return set()

    # Quiet sources last published some weeks before the recording.
    assert any(sources(NOW - timedelta(weeks=weeks)) == {feed.name} for weeks in range(6))


def test_reads_an_atom_feed():
    headlines = fetch_headlines(NOW, get=recorded_feeds)

    article = next(headline for headline in headlines if headline.source == "theconversation")
    assert article.title == (
        "Le libéralisme économique et autoritaire, ciment des électorats de droite et du RN"
    )
    assert article.summary.startswith("Présidentielle 2027 : une enquête révèle")
    assert article.link == (
        "https://theconversation.com/le-liberalisme-economique-et-autoritaire"
        "-ciment-des-electorats-de-droite-et-du-rn-298294"
    )
    assert article.published == datetime(2026, 12, 21, 14, 52, 30, tzinfo=UTC)


def test_reads_iso_dates():
    dates = [h.published for h in fetch_headlines(NOW, get=recorded_feeds) if h.source == "lcp"]

    assert dates[0] == datetime(2026, 12, 24, 7, 20, 13, tzinfo=UTC)


def test_reads_a_feed_with_an_undeclared_namespace_prefix():
    # As in Les Républicains' feed.
    media = b'<media:content url="https://news.example/1.jpg" medium="image" /></item>'
    body = feed_of(item("Présidentielle : débat"))("").replace(b"</item>", media)

    assert titles(lambda url: body) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "title",
    [
        "Les Français et les programmes présidentiels",
        "Hollande jugé plus présidentiable que Glucksmann",
        "Parrainages : Mélenchon franchit le cap des 550 000 signatures",
        "La primaire de la droite et du centre divise",
        "Intentions de vote : Le Pen en tête",
        "Sondage Elabe : Bardella largement en tête au premier tour",
        "Bardella leads French poll for 2027 Élysée race",
        "Primaire socialiste : trois candidats en lice",
    ],
)
def test_campaign_news_counts_as_election_news(title):
    assert titles(feed_of(item(title))) == [title]


def test_markup_that_a_feed_escaped_twice_is_removed():
    [headline] = fetch_headlines(
        NOW, get=feed_of(item("Présidentielle", "Un débat.&lt;!-- wp:buttons --&gt; Suite."))
    )

    assert headline.summary == "Un débat. Suite."


def test_general_feeds_keep_only_election_items():
    kept = titles(recorded_feeds)

    assert "Loger dans du carton, l’avenir de la construction ?" not in kept
    assert "Les Polynésiens iront aux urnes plus tôt que prévu pour la présidentielle" in kept


@pytest.mark.parametrize(
    "title",
    [
        "Präsidentschaftswahl in Frankreich vorverlegt",
        "French presidential election brought forward by a week",
        "France: who will win the presidency in 2027?",
        "Las presidenciales francesas se adelantan una semana",
        "François Hollande se met en scène avant la présidentielle en France",
    ],
)
def test_foreign_outlets_contribute_french_election_news(title):
    assert titles(from_one("rts", item(title))) == [title]


@pytest.mark.parametrize(
    "title",
    [
        "À la veille de la présidentielle serbe, le candidat étudiant reste favori",
        "Präsidentschaftswahl in Polen",
        "US presidential hopefuls court Iowa",
        "France sends frigate to the Gulf",
    ],
)
def test_foreign_outlets_do_not_contribute_other_news(title):
    get = from_one("rts", item(title), item("Présidentielle en France : débat"))

    assert titles(get) == ["Présidentielle en France : débat"]


def test_summaries_are_plain_text():
    summaries = [headline.summary for headline in fetch_headlines(NOW, get=recorded_feeds)]

    assert any(summaries)
    assert not [summary for summary in summaries if "<" in summary or "&nbsp;" in summary]


def test_long_summaries_are_cut_at_a_word():
    [headline] = fetch_headlines(NOW, get=feed_of(item("Présidentielle", "mot " * 1000)))

    assert len(headline.summary) <= 300
    assert headline.summary.endswith("mot…")


def test_betting_talk_beyond_the_cut_still_drops_the_item():
    leak = item("Présidentielle : Lisnard", "mot " * 1000 + "Il est à 32 % sur Polymarket.")

    assert titles(feed_of(leak, item("Présidentielle : débat"))) == ["Présidentielle : débat"]


def test_an_election_mention_beyond_the_cut_does_not_make_an_item_relevant():
    aside = item("Un essaim de drones au Danemark", "mot " * 1000 + "avant la présidentielle")

    assert titles(feed_of(aside, item("Présidentielle : débat"))) == ["Présidentielle : débat"]


BETTING_TITLES = (FIXTURES / "betting_headlines.txt").read_text(encoding="utf-8").splitlines()


@pytest.mark.parametrize("title", BETTING_TITLES)
def test_headline_quoting_betting_markets_never_reaches_jurors(title):
    get = feed_of(item(title), item("Présidentielle : le débat est fixé"))

    assert titles(get) == ["Présidentielle : le débat est fixé"]


@pytest.mark.parametrize(
    "leak",
    [
        {"summary": "Le maire de Cannes est donné à 29 % sur Polymarket."},
        {"summary": "Sa cote est passée à 3 contre 1."},
        {"summary": "Les sites de paris le donnent gagnant."},
        {"summary": "Bookmakers have her as favourite."},
        {"summary": "Les marchés&nbsp;<b>prédictifs</b> s'emballent."},
        # Invisible U+2060, seen in a real feed.
        {"summary": "Les marchés \u2060prédictifs s'emballent."},
        {"summary": "Les marche\u0301s pre\u0301dictifs s'emballent."},
        {"summary": "À suivre sur #PolymarketFR."},
        {"summary": "Les plateformes de prédiction donnent Lisnard à 29 %."},
        {"summary": "Bet365 donne Le Pen gagnante."},
        {"summary": "Le maire de Cannes est coté à 3,40."},
        {"summary": "Le Pen, cotée à 2,00, devance Lisnard."},
        {"summary": "Lisnard est désormais à 5/1."},
        {"summary": "Le Pen is a 3-to-1 favourite."},
        {"summary": "Prediction-market traders favour Le Pen."},
        {"summary": "Des traders ont misé trois millions de dollars sur Le Pen."},
        {"link": "https://news.example/presidentielle-lisnard-en-tete-sur-polymarket"},
    ],
)
def test_betting_reference_outside_the_title_drops_the_whole_item(leak):
    get = feed_of(item("Présidentielle : Lisnard en forme", **leak), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "leak",
    [
        "Selon 𝗣𝗼𝗹𝘆𝗺𝗮𝗿𝗸𝗲𝘁, Lisnard est à 32 %.",  # bold, as seen on social media
        "Lisnard à 32 % sur 𝘗𝘰𝘭𝘺𝘮𝘢𝘳𝘬𝘦𝘵.",
        "Lisnard flambe sur Ｐｏｌｙｍａｒｋｅｔ.",
        "Lisnard flambe sur Ⓟⓞⓛⓨⓜⓐⓡⓚⓔⓣ.",
        "Lisnard flambe sur ᴘᴏʟʏᴍᴀʀᴋᴇᴛ.",
        "Lisnard sur P\u0332o\u0332l\u0332y\u0332m\u0332a\u0332r\u0332k\u0332e\u0332t\u0332.",
        "Lisnard flambe sur Р\u043elym\u0430rk\u0435t.",  # Cyrillic Р, о, а and е
        "Les 𝐛𝐨𝐨𝐤𝐦𝐚𝐤𝐞𝐫𝐬 donnent Le Pen gagnante.",
        "Sa 𝘤𝘰𝘵𝘦 grimpe.",
        "Lisnard flambe sur ᴾᵒˡʸᵐᵃʳᵏᵉᵗ.",
        "Lisnard flambe sur 🅿🅾🅻🆈🅼🅰🆁🅺🅴🆃.",
        "Lisnard flambe sur 🅟🅞🅛🅨🅜🅐🅡🅚🅔🅣.",
        "Lisnard sur P\u20e3o\u20e3l\u20e3y\u20e3m\u20e3a\u20e3r\u20e3k\u20e3e\u20e3t\u20e3.",
        "Lisnard flambe sur Poly\ufe0fmar\u034fket.",
        "Lisnard flambe sur Pòlymárket.",
        "Lisnard flambe sur \u0420\u043el\u0443m\u0430r\u043a\u0435\u0442.",  # Cyrillic
        "Lisnard flambe sur P\u03bflym\u03b1r\u03baet.",  # Greek
        "Betfair™ donne Lisnard à 29 %.",
        "Lisnard à 29 % (Unibet®).",
        "Les bookmakers¹ donnent Lisnard à 29 %.",
        "Les 𝗺𝗮𝗿𝗰𝗵𝗲́𝘀 𝗽𝗿𝗲́𝗱𝗶𝗰𝘁𝗶𝗳𝘀 s'emballent.",
    ],
)
def test_styled_or_lookalike_letters_do_not_hide_betting_talk(leak):
    get = feed_of(item("Présidentielle : Lisnard en forme", leak), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "markup",
    [
        '<a href="https://polymarket.com/event/x">Lisnard à 29 %</a>',
        '<img alt="Graphique Polymarket"> Lisnard à 29 %',
        '&lt;a href="https://polymarket.com/event/x"&gt;Lisnard à 29 %&lt;/a&gt;',
        '&amp;lt;a href="https://polymarket.com/event/x"&amp;gt;Lisnard à 29 %',
        "Lisnard à 29 % sur Poly<b>market</b>",
    ],
)
def test_betting_talk_inside_markup_still_drops_the_item(markup):
    get = feed_of(item("Présidentielle : Lisnard", markup), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "leak",
    [
        "Lisnard flambe sur Poly Market.",
        "Oddsmakers have Le Pen in front.",
        "US sportsbooks favour Le Pen.",
        "Predictive markets give Lisnard 32%.",
        "Forecasting markets give Lisnard 32%.",
        "Event contracts on Le Pen are up.",
        "Le Pen has an implied probability of 35%.",
        "Le Pen is the 5/1 favourite.",
        "DraftKings has Le Pen in front.",
        "Lisnard, coté 1,85, inquiète le RN.",
        "Des Américains ont misé 2 M€ sur Le Pen.",
        "Les traders misent sur Jordan Bardella à 35 %.",
        "Les marchés de prévision donnent Lisnard à 32 %.",
        "Les marchés prévisionnels donnent Lisnard à 32 %.",
        "Eine Wettplattform sieht Le Pen vorn.",
        "Die Wetteinsätze auf Le Pen steigen.",
        "Le Pen führt mit einer Quote von 1,85.",
        "Prognose-Märkte geben Lisnard 32 Prozent.",
        "Los inversores apuestan 2 millones por Le Pen.",
        "Las plataformas de predicción dan un 32 % a Lisnard.",
        "Los mercados de pronósticos dan un 32 % a Lisnard.",
        "Le Pen, con una cuota 1,85, es la favorita.",
    ],
)
def test_more_betting_talk_never_reaches_jurors(leak):
    get = feed_of(item("Présidentielle : Lisnard", leak), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


def test_styled_letters_are_shown_as_plain_ones():
    assert titles(feed_of(item("𝗣𝗿𝗲́𝘀𝗶𝗱𝗲𝗻𝘁𝗶𝗲𝗹𝗹𝗲 𝟮𝟬𝟮𝟳 : débat"))) == ["Présidentielle 2027 : débat"]


@pytest.mark.parametrize(
    "leak",
    [
        "Die Wettquoten sehen Le Pen vorn.",
        "Auf den Wettmärkten liegt Lisnard bei 32 Prozent.",
        "Buchmacher sehen Le Pen als Favoritin.",
        "Prognosemärkte geben Lisnard 32 Prozent.",
        "Tausende wetten auf Le Pen.",
        "Las casas de apuestas dan ganadora a Le Pen.",
        "Los mercados de predicción dan un 32 % a Lisnard.",
        "Le Pen, con una cuota de 2,10, es la favorita.",
    ],
)
def test_betting_talk_in_other_languages_never_reaches_jurors(leak):
    get = feed_of(item("Présidentielle : Lisnard", leak), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "title",
    [
        "Présidentielle : David Lisnard en meeting sur la Côte d'Azur",
        "Présidentielle : la cote de popularité de Marine Le Pen recule",
        "Présidentielle : la cote d’avenir de Philippe progresse dans le baromètre Ipsos",
        "Présidentielle : la mise en place d'un fonds de 3 millions d'euros promise par Attal",
        "Présidentielle : Glucksmann mise sur les électeurs modérés",
        "Présidentielle : Raphaël Glucksmann réunit ses militants à Paris sur les quais",
        "Présidentielle 2027 : un pari pour la gauche réformiste",
        "Présidentielle : à Paris, les candidats en campagne",
        "Présidentielle : Mélenchon à 14 % dans un sondage Ipsos",
        "Présidentielle : der Wettbewerb um die Mitte, laut Umfrage liegt Le Pen bei 34 Prozent",
        "Présidentielle : Le Pen lidera la encuesta con un 34 %, con cuotas de género en la lista",
        "Présidentielle : eine Quote von 80,5 Prozent Wahlbeteiligung",
        "Présidentielle : una cuota de 30 diputados",
        "Présidentielle : le PS mise à jour son programme à 3 millions d'euros",
        "Présidentielle : Bardella à 35 % au premier tour, 5 points d'avance, selon Elabe",
        "Présidentielle : Macron ha apostado por la continuidad, una apuesta arriesgada",
    ],
)
def test_ordinary_political_wording_and_polls_are_kept(title):
    link = "https://news.example/meeting-a-paris-la-dynamique-est-de-notre-cote"

    assert titles(feed_of(item(title, link=link))) == [title]


def test_old_items_are_dropped():
    old = item("Présidentielle : vieux", date="Fri, 11 Dec 2026 17:00:00 GMT")
    recent = item("Présidentielle : récent", date="Sun, 13 Dec 2026 11:00:00 GMT")

    assert titles(feed_of(old, recent)) == ["Présidentielle : récent"]


def test_items_dated_in_the_future_are_dropped():
    future = item("Présidentielle : futur", date="Fri, 01 Jan 2027 08:00:00 GMT")

    assert titles(feed_of(future, item("Présidentielle : débat"))) == ["Présidentielle : débat"]


def test_same_story_from_several_feeds_appears_once():
    get = feed_of(item("Présidentielle : débat"))

    assert len(fetch_headlines(NOW, get=get)) == 1


def test_no_source_gives_more_than_three_headlines():
    stories = [
        item(f"Présidentielle : épisode {n}", date=f"Sat, 26 Dec 2026 0{n}:00:00 GMT")
        for n in range(8)
    ]

    assert titles(from_one("lacroix", *stories)) == [
        "Présidentielle : épisode 7",
        "Présidentielle : épisode 6",
        "Présidentielle : épisode 5",
    ]


def test_a_story_cut_from_one_source_can_still_come_from_another():
    shared = item("Présidentielle France : commun", date="Sat, 26 Dec 2026 01:00:00 GMT")
    newer = [item(f"Présidentielle France : épisode {n}") for n in range(3)]
    feeds = {feed.url: feed_of() for feed in FEEDS}
    feeds[FEEDS[0].url], feeds[FEEDS[1].url] = feed_of(*newer, shared), feed_of(shared)

    headlines = fetch_headlines(NOW, get=lambda url: feeds[url](url))

    assert [headline.source for headline in headlines][-1] == FEEDS[1].name


def test_busy_sources_give_way_first_however_old_the_only_headline_of_a_quiet_one_is():
    busy = [feed.name for feed in FEEDS if not feed.campaign][:14]

    def get(url):
        name = next(feed.name for feed in FEEDS if feed.url == url)
        if name == "elabe":
            poll = "Présidentielle : sondage France"
            return feed_of(item(poll, date="Mon, 14 Dec 2026 08:00:00 GMT"))(url)
        if name in busy:
            return feed_of(*(item(f"Présidentielle France {name} {n}") for n in range(3)))(url)
        return feed_of()(url)

    headlines = fetch_headlines(NOW, get=get)

    assert len(headlines) == MAX_HEADLINES == 40
    assert "elabe" in {headline.source for headline in headlines}
    # 14 sources with 3 items and one with 1 make 43: three of the third places give way.
    assert sum(headline.title.endswith(" 2") for headline in headlines) == 11


def test_a_party_or_campaign_gives_one_headline_and_every_other_source_three():
    def get(url):
        name = next(feed.name for feed in FEEDS if feed.url == url)
        return feed_of(*(item(f"Présidentielle France {name} {n}") for n in range(3)))(url)

    by_source = Counter(headline.source for headline in fetch_headlines(NOW, get=get))

    parties = {feed.name for feed in FEEDS if feed.campaign}
    assert len(parties) == 11  # SPEC.md's "Parties and campaigns"
    assert {by_source[name] for name in parties if name in by_source} == {1}
    assert max(by_source[name] for name in by_source if name not in parties) <= 3
    assert sum(by_source.values()) == 40


@pytest.mark.parametrize("date", ["", "bientôt", "0001-01-01T00:00:00+01:00"])
def test_item_without_a_usable_date_is_skipped(date):
    get = feed_of(item("Présidentielle : sans date", date=date), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "failure",
    [OSError("down"), b"<html>not a feed", b'<?xml version="1.0" encoding="x-none"?><rss/>'],
)
def test_one_broken_feed_is_logged_and_skipped(failure, caplog):
    def get(url):
        if url != FEEDS[0].url:
            return recorded_feeds(url)
        if isinstance(failure, Exception):
            raise failure
        return failure

    headlines = fetch_headlines(NOW, get=get)

    assert headlines
    assert FEEDS[0].name in caplog.text


def test_no_headlines_at_all_is_an_error():
    with pytest.raises(NewsError):
        fetch_headlines(NOW, get=feed_of())


@pytest.mark.live
def test_live_feeds(caplog):
    headlines = fetch_headlines(datetime.now(UTC))

    assert headlines
    assert not caplog.records, "every feed should answer"


@pytest.mark.live
@pytest.mark.parametrize("feed", FEEDS, ids=lambda feed: feed.name)
def test_live_feed_still_allows_reading(feed):
    """The automatic part of the rule in SPEC.md, "Which sources may be read"."""
    root = "/".join(feed.url.split("/")[:3])
    robots = RobotFileParser()
    try:
        robots.parse(get_bytes(f"{root}/robots.txt").decode("utf-8", "replace").splitlines())
    except HTTPError as error:
        assert error.code == 404, "robots.txt refused"
        robots.parse([])
    try:
        reservation = get_bytes(f"{root}/.well-known/tdmrep.json").decode("utf-8", "replace")
    except HTTPError as refusal:
        # Some servers refuse the whole folder, so a file that cannot exist gets the same answer.
        with pytest.raises(HTTPError) as missing:
            get_bytes(f"{root}/.well-known/no-such-file.json")
        assert refusal.code == missing.value.code, "tdmrep.json refused"
        reservation = ""

    readers = (USER_AGENT, "Claude-User", "ChatGPT-User", "Perplexity-User", "MistralAI-User")
    assert [reader for reader in readers if not robots.can_fetch(reader, feed.url)] == []
    assert "tdm-reservation" not in reservation


def test_a_summary_that_reads_as_betting_only_once_shortened_is_dropped():
    # Cut after "cote", the poll term "cote de popularité" looks like odds to the jury's check.
    padding = "mot " * 70
    whole = item("Présidentielle : sondage", f"{padding}sa cote de popularité baisse encore ici")
    kept = item("Présidentielle : débat")

    assert titles(feed_of(whole, kept)) == ["Présidentielle : débat"]


@pytest.mark.parametrize(
    "title",
    [
        "Présidentielle : DeepSeek voit Bardella gagner",
        "Présidentielle 2027 : l’IA Claude, d’Anthropic, prédit le vainqueur",
        "Présidentielle : ChatGPT et Claude désignent leur favori",
    ],
)
def test_a_headline_about_a_jurors_model_is_dropped(title):
    kept = "Présidentielle : débat"

    assert titles(feed_of(item(title), item(kept))) == [kept]


@pytest.mark.parametrize(
    "title",
    [
        "Présidentielle : Claude Guéant soutient Retailleau",
        "Présidentielle : « j’ai voté Mélenchon », dit Jean-Claude",
        "Présidentielle : l’IA s’invite dans la campagne",
    ],
)
def test_the_first_name_claude_and_ai_in_general_are_kept(title):
    assert titles(feed_of(item(title))) == [title]


# --- Headlines that name a candidate ---


def named(get):
    """The titles that are kept when the tracked candidates count, and none if nothing is."""
    try:
        return [h.title for h in fetch_headlines(NOW, get=get, candidates=CANDIDATES)]
    except NewsError:
        return []


@pytest.mark.parametrize(
    "title",
    [
        "David Lisnard réclame une baisse des impôts",
        "Lisnard : « le pays est à genoux »",
        "Dominique de Villepin à Berlin",
        "Villepin à Berlin",
        "Édouard Philippe présente son programme",
        "Mélenchon en meeting au Havre",
        "MELENCHON en meeting au Havre",
        "Marine Le Pen devant la Cour de cassation",
        "La famille Le Pen se réunit",
        "Retailleau, Attal et Hollande dînent ensemble",
        "Glucksmann publie un livre",
        "Bardella inaugure une permanence",
    ],
)
def test_an_item_that_names_a_tracked_candidate_counts_without_election_words(title):
    with pytest.raises(NewsError):
        titles(feed_of(item(title)))
    assert named(feed_of(item(title))) == [title]


@pytest.mark.parametrize(
    "title",
    [
        "Philippe le Bel, un roi entre deux mondes",  # a first name is not Édouard Philippe
        "Le roi Philippe visite Bruxelles",
        "Other chose à faire cette semaine",  # "Other" stands for nobody in particular
        "Le budget de la Sécurité sociale adopté",
        "Les parents Lepenseur et leurs enfants",
    ],
)
def test_a_name_that_is_not_a_tracked_candidate_does_not_count(title):
    assert named(feed_of(item(title))) == []


def test_a_surname_that_is_also_a_first_name_counts_only_with_the_first_name():
    assert named(feed_of(item("Édouard Philippe en visite"))) == ["Édouard Philippe en visite"]
    assert named(feed_of(item("Philippe Poutou en visite"))) == []


def test_a_source_abroad_naming_a_candidate_must_still_mention_france():
    get = from_one(
        "tagesschau",
        item("Hollande trifft Scholz zum Gespräch"),
        item("Hollande, ancien président français, parle"),
    )

    assert named(get) == ["Hollande, ancien président français, parle"]


def test_headlines_that_name_a_candidate_are_still_filtered_for_betting():
    get = feed_of(item("Lisnard donné à 29 % sur Polymarket"), item("Lisnard en meeting"))

    assert named(get) == ["Lisnard en meeting"]


def test_a_source_gives_its_slots_to_the_items_that_name_a_candidate_first():
    minor = [
        item(f"Présidentielle : appel {n}", date=f"Sat, 26 Dec 2026 1{n}:00:00 GMT")
        for n in range(3)
    ]
    older = item("Lisnard répond à ses détracteurs", date="Sun, 20 Dec 2026 08:00:00 GMT")

    kept = named(from_one("lacroix", *minor, older))

    assert "Lisnard répond à ses détracteurs" in kept
    assert "Présidentielle : appel 0" not in kept  # the oldest of the three gave way
    assert len(kept) == 3


def test_without_candidates_the_slots_go_to_the_newest_as_before():
    minor = [
        item(f"Présidentielle : appel {n}", date=f"Sat, 26 Dec 2026 1{n}:00:00 GMT")
        for n in range(3)
    ]
    older = item("Présidentielle : Lisnard répond", date="Sun, 20 Dec 2026 08:00:00 GMT")

    assert "Présidentielle : Lisnard répond" not in titles(from_one("lacroix", *minor, older))


def test_a_full_list_gives_every_sources_first_place_to_an_item_that_names_a_candidate():
    """The first places go one to a source, and a source's first is the item that names one."""

    def get(url):
        name = next(feed.name for feed in FEEDS if feed.url == url)
        return feed_of(
            item(f"Présidentielle France {name} première", date="Sat, 26 Dec 2026 12:00:00 GMT"),
            item(f"Présidentielle France {name} deuxième", date="Sat, 26 Dec 2026 11:00:00 GMT"),
            item(f"Lisnard France {name} troisième", date="Sat, 26 Dec 2026 05:00:00 GMT"),
        )(url)

    chosen = named(get)

    assert len(chosen) == 40
    # 46 sources, 40 places: all go to the first places, which name a candidate.
    assert all(t.startswith("Lisnard") for t in chosen)


# --- Feeds that failed ---


def test_a_feed_that_failed_is_reported_with_the_reason():
    def get(url):
        if url == FEEDS[0].url:
            raise HTTPError(url, 403, "Forbidden", {}, None)
        if url == FEEDS[1].url:
            return b"<rss><channel><item><title>Un</item></channel></rss>"
        return recorded_feeds(url)

    news = read_news(NOW, get=get)

    failed = {failure.feed: failure.error for failure in news.failed}
    assert set(failed) == {FEEDS[0].name, FEEDS[1].name}
    assert "403" in failed[FEEDS[0].name]
    assert failed[FEEDS[1].name]
    assert news.headlines


def test_a_feed_with_nothing_on_the_election_has_not_failed():
    news = read_news(NOW, get=from_one("lacroix", item("Présidentielle : débat")))

    assert news.failed == []


def test_a_long_reason_is_cut():
    def get(url):
        raise OSError("x" * 1000)

    with pytest.raises(NewsError):
        read_news(NOW, get=get)

    def some(url):
        if url == FEEDS[0].url:
            raise OSError("x" * 1000)
        return recorded_feeds(url)

    [failure] = read_news(NOW, get=some).failed
    assert len(failure.error) <= 200


def test_fetch_headlines_gives_the_same_headlines_as_read_news():
    assert (
        fetch_headlines(NOW, recorded_feeds, CANDIDATES)
        == read_news(NOW, recorded_feeds, CANDIDATES).headlines
    )


def test_a_campaign_feed_gives_its_one_place_to_the_item_that_names_a_candidate():
    minor = [
        item(f"Présidentielle : appel {n}", date=f"Sat, 26 Dec 2026 1{n}:00:00 GMT")
        for n in range(3)
    ]
    older = item("Lisnard répond à ses détracteurs", date="Sun, 20 Dec 2026 08:00:00 GMT")

    assert named(from_one("upr", *minor, older)) == ["Lisnard répond à ses détracteurs"]


def test_the_feeds_marked_as_parties_or_campaigns_are_those_of_the_specs_section():
    spec = (Path(__file__).parent.parent / "SPEC.md").read_text()
    section = spec.split("| **Parties and campaigns** | | | |\n")[1].split("| **Polling")[0]
    listed = re.findall(r"^\| `(\w+)`:", section, flags=re.MULTILINE)

    assert [feed.name for feed in FEEDS if feed.campaign] == listed
