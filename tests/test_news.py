from datetime import UTC, datetime
from html import escape
from pathlib import Path

import pytest

from fetchers.news import FEEDS, NewsError, fetch_headlines

FIXTURES = Path(__file__).parent / "fixtures/news"
NOW = datetime(2026, 12, 26, 12, tzinfo=UTC)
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


def test_returns_latest_election_headlines_newest_first():
    headlines = fetch_headlines(NOW, get=recorded_feeds)

    assert headlines[0].title == (
        'Election présidentielle avancée d\'une semaine : "Quelle plaisanterie", '
        "réagit Marine Tondelier"
    )
    assert headlines[0].source == "franceinfo"
    assert headlines[0].published == datetime(2026, 12, 26, 10, 39, 53, tzinfo=UTC)
    dates = [headline.published for headline in headlines]
    assert dates == sorted(dates, reverse=True)
    assert {headline.source for headline in headlines} == {feed.name for feed in FEEDS}


def test_general_feeds_keep_only_election_items():
    kept = titles(recorded_feeds)

    assert "Carnac, il y a 7 000 ans, un monde déjà connecté" not in kept
    assert "Présidentielle française avancée d'une semaine, des réactions mitigées" in kept


def test_summaries_are_plain_text():
    summaries = [headline.summary for headline in fetch_headlines(NOW, get=recorded_feeds)]

    assert any(summaries)
    assert not [summary for summary in summaries if "<" in summary or "&nbsp;" in summary]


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
        # France 24 puts invisible U+2060 characters in its text.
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
    ],
)
def test_ordinary_political_wording_and_polls_are_kept(title):
    link = "https://news.example/meeting-a-paris-la-dynamique-est-de-notre-cote"

    assert titles(feed_of(item(title, link=link))) == [title]


def test_old_items_are_dropped():
    old = item("Présidentielle : vieux", date="Fri, 18 Dec 2026 11:00:00 GMT")
    recent = item("Présidentielle : récent", date="Sun, 20 Dec 2026 11:00:00 GMT")

    assert titles(feed_of(old, recent)) == ["Présidentielle : récent"]


def test_items_dated_in_the_future_are_dropped():
    future = item("Présidentielle : futur", date="Fri, 01 Jan 2027 08:00:00 GMT")

    assert titles(feed_of(future, item("Présidentielle : débat"))) == ["Présidentielle : débat"]


def test_same_story_from_several_feeds_appears_once():
    get = feed_of(item("Présidentielle : débat"))

    assert len(fetch_headlines(NOW, get=get)) == 1


def test_caps_the_number_of_headlines():
    get = feed_of(*(item(f"Présidentielle : épisode {n}") for n in range(50)))

    assert len(fetch_headlines(NOW, get=get)) == 30


def test_item_without_a_usable_date_is_skipped():
    get = feed_of(item("Présidentielle : sans date", date=""), item("Présidentielle : débat"))

    assert titles(get) == ["Présidentielle : débat"]


@pytest.mark.parametrize("failure", [OSError("down"), b"<html>not a feed"])
def test_one_broken_feed_is_logged_and_skipped(failure, caplog):
    def get(url):
        if url != FEEDS[0].url:
            return recorded_feeds(url)
        if isinstance(failure, Exception):
            raise failure
        return failure

    headlines = fetch_headlines(NOW, get=get)

    assert {headline.source for headline in headlines} == {"france24", "rfi", "publicsenat"}
    assert "franceinfo" in caplog.text


def test_no_headlines_at_all_is_an_error():
    with pytest.raises(NewsError):
        fetch_headlines(NOW, get=feed_of())


@pytest.mark.live
def test_live_feeds(caplog):
    headlines = fetch_headlines(datetime.now(UTC))

    assert headlines
    assert not caplog.records, "every feed should answer"
