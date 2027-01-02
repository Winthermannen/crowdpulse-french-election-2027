"""The three favourites of the crowd, and what the page holds that bears on their odds.

SPEC.md, "Dashboard", says what it shows. The odds are taken as given: this module never
questions them. It says only what the recorded poll, election facts and headlines show about each
favourite, and says so when they do not explain the odds. It is built for the page alone: no juror
reads it, and nothing here is written anywhere.
"""

import unicodedata
from dataclasses import dataclass
from datetime import date as Date
from html import escape

from fetchers.evidence import Evidence
from mcp_server.day_record import DayRecord
from mcp_server.divergence import Forecast
from mcp_server.ledger import Snapshot

COUNT = 3
LEADING_POLL_PLACES = 3  # in the poll's top three, the poll is said to point the same way
MOST_EVENTS = 2


@dataclass(frozen=True)
class Favourite:
    """A favourite of the crowd, with the evidence that bears on its odds."""

    name: str
    odds: float
    facts: tuple[str, ...]  # plain sentences, each from the evidence
    agrees: bool | None  # True: the poll points the same way; False: it does not; None: no poll


def favourites(day: Snapshot, record: DayRecord | None) -> list[Favourite]:
    """The three named candidates with the highest crowd odds on `day`, highest first.

    `record` is the record of that same day, if it has one. Without it the page holds no evidence
    and every favourite has no facts.
    """
    named = [forecast for forecast in day.forecasts if forecast.candidate != "Other"]
    top = sorted(named, key=lambda forecast: forecast.crowd_prob, reverse=True)[:COUNT]
    return [_favourite(forecast, record) for forecast in top]


def _favourite(forecast: Forecast, record: DayRecord | None) -> Favourite:
    if record is None:
        return Favourite(forecast.candidate, forecast.crowd_prob, (), None)
    name, evidence = forecast.candidate, record.evidence
    facts = [_poll_fact(name, evidence), *_duel_facts(name, evidence)]
    facts += [*_candidacy_facts(name, evidence), *_event_facts(name, evidence)]
    facts.append(_headline_fact(len(record.headlines)))
    return Favourite(name, forecast.crowd_prob, tuple(facts), _agrees(name, evidence))


def _place(name: str, evidence: Evidence) -> int | None:
    """The candidate's place in the poll, from 1, or None if the poll does not list them."""
    for place, score in enumerate(evidence.poll.scores, 1):
        if _same(name, score.name):
            return place
    return None


def _agrees(name: str, evidence: Evidence) -> bool:
    place = _place(name, evidence)
    return place is not None and place <= LEADING_POLL_PLACES


def _poll_fact(name: str, evidence: Evidence) -> str:
    poll = evidence.poll
    place = _place(name, evidence)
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
    key = _plain(name.partition(" ")[2] or name)
    mentioned = [
        event
        for event in evidence.events
        if key in _plain(event.title) or key in _plain(event.description)
    ]
    latest = sorted(mentioned, key=lambda event: event.day or Date.min, reverse=True)
    return [f"The election calendar lists, on {e.date}: {e.title}." for e in latest[:MOST_EVENTS]]


def _headline_fact(count: int) -> str:
    return (
        f"The {count} headlines of the day are kept as links only, so this page cannot say "
        "what the news said about them."
    )


def _plain(text: str) -> str:
    """Lower case without accents, so that names written differently still compare equal."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _same(name: str, other: str) -> bool:
    """Whether two spellings are the same person: in full, or by surname and first initial, as in
    the run-off polls ("M. Le Pen")."""
    a, b = _plain(name), _plain(other)
    if a == b:
        return True
    given_a, _, surname_a = a.partition(" ")
    given_b, _, surname_b = b.partition(" ")
    return bool(surname_a) and surname_a == surname_b and given_a[:1] == given_b[:1]


def section(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    """The opening section: the three favourites and why their odds are what they are."""
    if not days:
        return ""
    day = days[-1]
    chosen = favourites(day, records.get(day.date))
    cards = "".join(_card(rank, favourite) for rank, favourite in enumerate(chosen, 1))
    return (
        '<section id="favourites"><h2>The three favourites</h2>'
        f'<p class="intro">The crowd’s three highest prices on {_long(day.date)}. Polymarket’s '
        "prices are taken as they are. Under each is what the poll, the election facts and the "
        "headlines recorded for the day show about the candidate. It is a reading of that "
        "evidence, not what any bettor thought, and the page says where it does not explain "
        f"the price.</p>{cards}</section>"
    )


def _card(rank: int, favourite: Favourite) -> str:
    facts = "".join(f"<li>{escape(fact)}</li>" for fact in favourite.facts)
    return (
        f'<article class="favourite"><div class="subject"><h3>{rank}. {escape(favourite.name)}'
        f'</h3><p class="odds"><strong>{favourite.odds:.1%}</strong> crowd</p></div>'
        f"<div><p>{escape(_verdict(favourite))}</p>"
        f'{f"<ul>{facts}</ul>" if facts else ""}</div></article>'
    )


def _verdict(favourite: Favourite) -> str:
    match favourite.agrees:
        case True:
            return (
                "The poll points the same way: the candidate is among its leaders. It cannot "
                "show how much of the price comes from it, so the full reason is uncertain."
            )
        case False:
            return (
                "The evidence held here does not explain this price. The reason is uncertain: "
                "it may lie in something the page does not hold."
            )
        case None:
            return (
                "No poll or election facts are recorded for this day, so the page cannot say "
                "why the price is what it is. The reason is unknown."
            )


def _long(day: Date) -> str:
    return f"{day.day} {day:%B %Y}"
