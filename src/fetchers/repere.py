"""The open Repère 2027 dataset on data.gouv.fr. SPEC.md, "Evidence source", explains the rules."""

import json
import logging
import re
import textwrap
from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
from http.client import HTTPException

from fetchers.evidence import (
    CalendarEvent,
    Candidacy,
    Duel,
    Evidence,
    EvidenceError,
    Matchup,
    PanelPoll,
    Poll,
    Score,
    could_anchor,
    panel_texts,
)
from fetchers.http import get_bytes
from fetchers.news import could_anchor_text

DATASET = "presidentielle-2027-sondages-candidatures-et-projection-departementale"
DATASET_URL = f"https://www.data.gouv.fr/api/1/datasets/{DATASET}/"
PAGE_URL = f"https://www.data.gouv.fr/datasets/{DATASET}"
ROWS_URL = "https://tabular-api.data.gouv.fr/api/resources/{id}/data/?page_size=50"
SOURCE = "Repère 2027, on data.gouv.fr, under the Licence Ouverte 2.0"
LICENCE = "lov2"
FILES = {
    "wave": "intentions-vote-vague-reference.csv",
    "duels": "duels-second-tour.csv",
    "candidacies": "candidatures-presidentielle-2027.csv",
    "calendar": "calendrier-presidentielle-2027.csv",
}
POLLS_FILE = "sondages-presidentielle-2027.csv"  # every poll since August, for the panel
MAX_PAGES = 5  # the largest file has 50 rows, which is one page
RECENT = timedelta(days=30)  # how long a past event stays in the calendar
MAX_DESCRIPTION = 240
# Each score is a share of the votes cast, and a poll names at most everyone who runs.
MAX_TOTAL = 101
PANEL_AGE = timedelta(days=30)  # the panel holds only polls this recent
MAX_POLLSTERS = 8
MIN_NAMES = 5  # fewer than this in the first hypothesis means that the text was misread
MIN_TOTAL = 90  # a first hypothesis names nearly everyone, so much less means lost names
# Two shares of one run-off add up to 100, give or take a rounding.
DUEL_TOTAL = (99, MAX_TOTAL)
MAX_DUELS = 8

NUMBER = r"\d+(?:,\d+)?"
NAME = r"[^\W\d_]+(?:[ '’-][^\W\d_]+)*"  # letters, joined by a space, a hyphen or an apostrophe
SCORE = re.compile(rf"(?P<name>{NAME}) (?P<percent>{NUMBER})")
DUEL = re.compile(  # "Le Pen 53 / Lisnard 47", after a colon, a comma or a semicolon
    rf"(?:^|[:,;]\s*)(?P<a>{NAME}) (?P<a_percent>{NUMBER}) / (?P<b>{NAME}) (?P<b_percent>{NUMBER})"
)
TRAILING_NOTE = re.compile(r"\s*\([^()]*\)\s*$")  # "(total 100, les cinq à 100)"

logger = logging.getLogger(__name__)


def read_repere(now: datetime, get: Callable[[str], bytes] = get_bytes) -> Evidence:
    """Return the dataset's reference poll, its run-off polls, who is running and the calendar.

    The files are read through data.gouv.fr's tabular API, because the files' own address is
    closed to programs by the site's `robots.txt`. Raises `EvidenceError` if the dataset cannot be
    read, or if its poll could show a juror betting odds.
    """
    try:
        return _read(now, get)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
        raise EvidenceError(f"the Repère 2027 dataset is unusable: {error!r}") from error


def _read(now: datetime, get: Callable[[str], bytes]) -> Evidence:
    dataset = json.loads(get(DATASET_URL))
    if dataset["license"] != LICENCE:
        raise EvidenceError(f"the dataset's licence is {dataset['license']!r}, not {LICENCE!r}")
    ids = {resource["title"]: resource["id"] for resource in dataset["resources"]}
    missing = [title for title in FILES.values() if title not in ids]
    if missing:
        raise EvidenceError(f"the dataset has no file {', '.join(missing)}")
    rows = {name: _rows(get, ids[title]) for name, title in FILES.items()}

    today = now.date()
    evidence = Evidence(
        source=SOURCE,
        link=PAGE_URL,
        poll=_poll(rows["wave"], today),
        duels=tuple(_duel(row) for row in rows["duels"]),
        candidacies=tuple(
            Candidacy(row["nom"], row["parti_ou_etiquette"], row["statut_code"])
            for row in rows["candidacies"]
        ),
        events=tuple(_events(rows["calendar"], today)),
        checked=max(
            (date.fromisoformat(row["date_verification"]) for row in rows["candidacies"]),
            default=None,
        ),
        panel=_panel(get, ids, today),
    )
    if could_anchor(evidence):
        raise EvidenceError("the dataset's wording could show a juror betting odds or a forecast")
    return evidence


def _rows(get: Callable[[str], bytes], resource: str) -> list[dict]:
    """Return every row of one file, following the pages."""
    url, rows = ROWS_URL.format(id=resource), []
    for _ in range(MAX_PAGES):
        page = json.loads(get(url))
        rows += page["data"]
        url = page["links"]["next"]
        if not url:
            return rows
        if not url.startswith(ROWS_URL.partition("{")[0]):
            raise EvidenceError(f"a page of rows points to {url}")
    raise EvidenceError(f"more than {MAX_PAGES} pages of rows")


def _poll(rows: Sequence[dict], today: date) -> Poll:
    if not rows:
        raise EvidenceError("the reference poll has no scores")
    first = rows[0]
    published = date.fromisoformat(first["date_publication_iso"])
    if published > today + timedelta(days=1):
        raise EvidenceError(f"the reference poll is dated {published}, in the future")
    if any(row["date_publication_iso"] != first["date_publication_iso"] for row in rows):
        raise EvidenceError("the reference poll holds more than one date")
    scores = tuple(
        sorted((Score(row["candidat"], _percent(row["intentions_vote_pct"])) for row in rows),
               key=lambda score: score.percent, reverse=True)
    )  # fmt: skip
    total = sum(score.percent for score in scores)
    if total > MAX_TOTAL or total <= 0:
        raise EvidenceError(f"the reference poll's scores add up to {total:g}, not about 100")
    return Poll(
        pollster=first["institut"],
        sponsor=first["commanditaire"] or "",
        published=published,
        fieldwork=(first["terrain"] or "").removeprefix("terrain ").strip(),
        sample=first["echantillon"] or "",
        scores=scores,
        link=first["url_source"] or "",
    )


def _duel(row: dict) -> Duel:
    return Duel(
        Score(row["candidat_a"], _percent(row["score_a_pct"])),
        Score(row["candidat_b"], _percent(row["score_b_pct"])),
        row["institut"],
        date.fromisoformat(row["date_publication_iso"]),
    )


def _percent(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 100:
        raise EvidenceError(f"{value!r} is not a percentage")
    return float(value)


def _events(rows: Sequence[dict], today: date) -> list[CalendarEvent]:
    """The events to come, and those of the last 30 days, without any that could anchor a juror."""
    events = []
    for row in rows:
        upcoming = row["statut"] == "à venir"
        day = date.fromisoformat(row["date_iso"]) if row["date_iso"] else None
        if not upcoming and not (day and today - RECENT <= day <= today):
            continue
        title, description = row["evenement"], row["description"] or ""
        if could_anchor_text(f"{title} {description}", ""):
            logger.warning("leaving out the calendar event %r: it could anchor a juror", title)
            continue
        description = textwrap.shorten(description, MAX_DESCRIPTION, placeholder="…")
        events.append(CalendarEvent(row["date"], day, title, description, upcoming))
    # Exact days come in order. The others ("early 2027") follow, as the file lists them.
    return sorted(events, key=lambda event: (event.day is None, event.day or date.max))


# --- The panel: the latest poll of each pollster ---


def _panel(get: Callable[[str], bytes], ids: dict[str, str], today: date) -> tuple[PanelPoll, ...]:
    """Return the latest poll of each pollster in the last 30 days, or nothing if it cannot be read.

    The reference poll is required and the panel is not: a juror does better with the panel, but a
    day with one poll is better than no day.
    """
    try:
        if POLLS_FILE not in ids:
            raise EvidenceError(f"the dataset has no file {POLLS_FILE}")
        return latest_polls(_rows(get, ids[POLLS_FILE]), today)
    except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("no poll panel today: %r", error)
    except EvidenceError as error:
        logger.warning("no poll panel today: %s", error)
    return ()


def latest_polls(rows: Sequence[dict], today: date) -> tuple[PanelPoll, ...]:
    """Read each pollster's latest poll of the last 30 days, newest first, at most 8 pollsters.

    A row that cannot be read, or that could anchor a juror, is skipped with a warning, and the
    pollster's previous poll stands in.
    """
    polls = [poll for row in rows if (poll := _panel_poll(row, today))]
    # The sort is stable, so the file's order breaks a tie.
    polls.sort(key=lambda poll: poll.published, reverse=True)
    latest: dict[str, PanelPoll] = {}
    for poll in polls:
        latest.setdefault(poll.pollster.casefold(), poll)
    return tuple(list(latest.values())[:MAX_POLLSTERS])


def _panel_poll(row: dict, today: date) -> PanelPoll | None:
    label = f"{row.get('institut')!r} of {row.get('date_publication_iso')}"
    try:
        poll = _read_panel_poll(row, today)
    except (EvidenceError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning("leaving out the panel poll %s: %s", label, error)
        return None
    # Only what was read is looked at, not the raw text: "Tondelier 2 contre 1" is a score.
    if poll and _could_anchor(poll):
        logger.warning("leaving out the panel poll %s: it could anchor a juror", label)
        return None
    return poll


def _could_anchor(poll: PanelPoll) -> bool:
    return any(could_anchor_text(text, "") for text in panel_texts(poll)) or (
        bool(poll.link) and could_anchor_text("", poll.link)
    )


def _read_panel_poll(row: dict, today: date) -> PanelPoll | None:
    """Return the poll, or None if it is too old. Raises if it cannot be read."""
    published = date.fromisoformat(row["date_publication_iso"])
    if published > today + timedelta(days=1):
        raise EvidenceError(f"dated {published}, in the future")
    if published < today - PANEL_AGE:
        return None
    pollster = " ".join(str(row["institut"] or "").split())
    if not pollster:
        raise EvidenceError("no pollster")
    text = row["principaux_enseignements"]
    if not isinstance(text, str):
        raise EvidenceError("no text to read the scores from")
    scores = tuple(sorted(_first_hypothesis(text), key=lambda score: -score.percent))
    if len(scores) < MIN_NAMES:
        raise EvidenceError(f"only {len(scores)} scores could be read")
    total = sum(score.percent for score in scores)
    if total > MAX_TOTAL or total < MIN_TOTAL:
        raise EvidenceError(f"the scores add up to {total:g}, not about 100")
    return PanelPoll(
        pollster=pollster,
        sponsor=" ".join(str(row["commanditaire"] or "").split()),
        published=published,
        scores=scores,
        duels=_matchups(text),
        link=row["url_source"] or "",
    )


def _share(text: str) -> float:
    return float(text.replace(",", "."))


def _first_hypothesis(text: str) -> tuple[Score, ...]:
    """Return the first run of "Name score" items in the free text: the first hypothesis.

    The pollster's text lists the hypotheses one after another, so a name that comes round again
    starts the next one. What comes before the run, and after it, is left unread.
    """
    run: list[Score] = []
    for item in re.split(r" · | ; ", text):
        item = TRAILING_NOTE.sub("", item.strip())
        # The first name of a hypothesis follows the words that introduce it, up to a colon.
        match = SCORE.fullmatch(re.split(r"[:)]\s*", item)[-1].strip())
        score = Score(match["name"], _share(match["percent"])) if match else None
        if score and score.name not in {given.name for given in run}:
            run.append(score)
        elif len(run) >= MIN_NAMES:
            break
        else:  # too short to be a hypothesis: start again, with this item if it is a score
            run = [score] if score else []
    return tuple(run)


def _matchups(text: str) -> tuple[Matchup, ...]:
    """Return the run-offs that the text gives as "A 53 / B 47". One that does not add up is not."""
    duels = []
    for match in DUEL.finditer(text):
        a, b = _share(match["a_percent"]), _share(match["b_percent"])
        if not DUEL_TOTAL[0] <= a + b <= DUEL_TOTAL[1]:
            logger.warning("leaving out the run-off %s %g / %s %g", match["a"], a, match["b"], b)
            continue
        duels.append(Matchup(Score(match["a"], a), Score(match["b"], b)))
    return tuple(duels[:MAX_DUELS])
