"""The open Repère 2027 dataset on data.gouv.fr. SPEC.md, "Evidence source", explains the rules."""

import json
import logging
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
    Poll,
    Score,
    could_anchor,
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
MAX_PAGES = 5  # the largest file has 50 rows, which is one page
RECENT = timedelta(days=30)  # how long a past event stays in the calendar
MAX_DESCRIPTION = 240
# Each score is a share of the votes cast, and a poll names at most everyone who runs.
MAX_TOTAL = 101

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
