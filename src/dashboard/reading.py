"""What the recorded evidence shows about a candidate's odds with the crowd.

SPEC.md, "Dashboard", says what the site shows of it. The odds are taken as given: this module
never questions them. It says only what the recorded poll, election facts and headlines show about
a candidate, and says so when they do not explain the odds. It is built for the site alone: no
juror reads it, and nothing here is written beside the ledger.
"""

import unicodedata
from dataclasses import dataclass
from datetime import date as Date

from fetchers.evidence import Evidence
from mcp_server.day_record import DayRecord

LEADING_POLL_PLACES = 3  # in the poll's top three, the poll is said to point the same way
MOST_EVENTS = 2

UNKNOWN = (
    "No poll or election facts are recorded for this day, so the page cannot say why the price "
    "is what it is. The reason is unknown."
)
SAME_WAY = (
    "The poll points the same way: the candidate is among its leaders. It cannot show how much "
    "of the price comes from it, so the full reason is uncertain."
)
UNEXPLAINED = (
    "The evidence held here does not explain this price. The reason is uncertain: it may lie in "
    "something the page does not hold."
)
OUTSIDER = (
    "One poll and a list of facts cannot show what drives a price, so the reason is uncertain."
)


@dataclass(frozen=True)
class Reading:
    """What the evidence says about one candidate."""

    summary: str  # whether it explains the odds
    facts: tuple[str, ...]  # plain sentences, each from the evidence


def read_evidence(name: str, record: DayRecord | None, leader: bool) -> Reading:
    """Read the `record` of a day for the candidate called `name`.

    Without a record there is no evidence, so there are no facts. Only for a `leader` of the crowd
    does the reading compare the price with the poll: a low price needs no explaining.
    """
    if record is None:
        return Reading(UNKNOWN, ())
    evidence = record.evidence
    place = _place(name, evidence)
    facts = (
        _poll_fact(name, place, evidence),
        *_duel_facts(name, evidence),
        *_candidacy_facts(name, evidence),
        *_event_facts(name, evidence),
        _headline_fact(len(record.headlines)),
    )
    if not leader:
        return Reading(OUTSIDER, facts)
    agrees = place is not None and place <= LEADING_POLL_PLACES
    return Reading(SAME_WAY if agrees else UNEXPLAINED, facts)


def _place(name: str, evidence: Evidence) -> int | None:
    """The candidate's place in the poll, from 1, or None if the poll does not list them."""
    for place, score in enumerate(evidence.poll.scores, 1):
        if _same(name, score.name):
            return place
    return None


def _poll_fact(name: str, place: int | None, evidence: Evidence) -> str:
    poll = evidence.poll
    who = f"{poll.pollster}’s poll, dated {_long(poll.published)}"
    if place is None:
        return f"{name} is not among the candidates in {who}."
    percent = poll.scores[place - 1].percent
    return f"{who}, has {name} at {percent:g}% in the first round, in place {place}."


def _duel_facts(name: str, evidence: Evidence) -> list[str]:
    facts = []
    for duel in evidence.duels:
        for own, other in ((duel.a, duel.b), (duel.b, duel.a)):
            if _same(name, own.name):
                facts.append(
                    f"In a run-off poll dated {_long(duel.published)} ({duel.pollster}), "
                    f"{name} has {own.percent:g}% against {other.name} with {other.percent:g}%."
                )
    return facts


def _candidacy_facts(name: str, evidence: Evidence) -> list[str]:
    said = {
        "declared": "has declared a candidacy",
        "likely": "is talked about as a candidate but has not declared",
        "withdrawn": "has withdrawn",
        "primary": "is in a primary",
    }
    found = [c for c in evidence.candidacies if _same(name, c.name)]
    if not found:
        return [f"{evidence.source} lists no candidacy for {name}."]
    return [
        f"{evidence.source} says {name} {said.get(c.status, c.status)}"
        f"{f' for {c.party}' if c.party else ''}."
        for c in found
    ]


def _event_facts(name: str, evidence: Evidence) -> list[str]:
    key = plain(name.partition(" ")[2] or name)
    mentioned = [
        event
        for event in evidence.events
        if key in plain(event.title) or key in plain(event.description)
    ]
    latest = sorted(mentioned, key=lambda event: event.day or Date.min, reverse=True)
    return [f"The election calendar lists, on {e.date}: {e.title}." for e in latest[:MOST_EVENTS]]


def _headline_fact(count: int) -> str:
    if count == 1:
        return (
            "The one headline of the day is kept as a link only, so this page cannot say what the "
            "news said."
        )
    return (
        f"The {count} headlines of the day are kept as links only, so this page cannot say what "
        "the news said."
    )


def plain(text: str) -> str:
    """Lower case without accents, so that names written differently still compare equal."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _same(name: str, other: str) -> bool:
    """Whether two spellings are the same person: in full, or by surname and first initial, as in
    the run-off polls ("M. Le Pen")."""
    a, b = plain(name), plain(other)
    if a == b:
        return True
    given_a, _, surname_a = a.partition(" ")
    given_b, _, surname_b = b.partition(" ")
    return bool(surname_a) and surname_a == surname_b and given_a[:1] == given_b[:1]


def _long(day: Date) -> str:
    return f"{day.day} {day:%B %Y}"
