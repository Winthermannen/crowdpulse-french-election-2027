"""What the jurors may read besides the news. SPEC.md, "Evidence source", explains the sources.

These are the types that the poll sources fill and the prompt, the day record and the dashboard
read. They hold public facts only: nothing here can carry the market odds.
"""

from dataclasses import dataclass
from datetime import date

from fetchers.news import could_anchor_text


class EvidenceError(Exception):
    """No poll could be read, or what was read cannot safely be shown to a juror."""


@dataclass(frozen=True)
class Score:
    name: str
    percent: float


@dataclass(frozen=True)
class Poll:
    """One first-round poll: what the pollster published, and when."""

    pollster: str
    sponsor: str  # who paid for it, empty if the source does not say
    published: date  # when the poll was published, or when its fieldwork ended if that is all
    fieldwork: str  # as the source writes it, empty if it does not say
    sample: str  # as the source writes it, empty if it does not say
    scores: tuple[Score, ...]  # highest first
    link: str  # the pollster's own notice if the source gives it


@dataclass(frozen=True)
class Duel:
    """One run-off poll."""

    a: Score
    b: Score
    pollster: str
    published: date


@dataclass(frozen=True)
class Matchup:
    """The two shares of one run-off, in the order that the pollster gave them."""

    a: Score
    b: Score


@dataclass(frozen=True)
class PanelPoll:
    """One pollster's latest poll, as far as its free-text summary could be read."""

    pollster: str
    sponsor: str  # empty if the source does not say
    published: date
    scores: tuple[Score, ...]  # the first hypothesis, highest first
    duels: tuple[Matchup, ...]  # empty if the poll has none
    link: str  # the pollster's own notice if the source gives it


@dataclass(frozen=True)
class Candidacy:
    name: str
    party: str
    status: str  # "declared", "likely" (talked about, not declared), "withdrawn" or "primary"


@dataclass(frozen=True)
class CalendarEvent:
    date: str  # as the source writes it: it can be a period or "early 2027"
    day: date | None  # the exact day, when there is one
    title: str
    description: str
    upcoming: bool


@dataclass(frozen=True)
class Evidence:
    """The latest poll and the election's basic facts, from one source."""

    source: str  # who published them
    link: str  # where to read them
    poll: Poll
    duels: tuple[Duel, ...]
    candidacies: tuple[Candidacy, ...]  # empty if the source has none
    events: tuple[CalendarEvent, ...]  # empty if the source has none
    checked: date | None  # when the source's maintainers last checked the candidacies
    # The latest poll of each pollster. Empty if the source has none, and in records made before
    # prompt version 3, which is why it has a default.
    panel: tuple[PanelPoll, ...] = ()


def panel_texts(poll: PanelPoll) -> list[str]:
    """Every piece of wording in a panel poll, one string each."""
    pieces = [poll.pollster, poll.sponsor, *(score.name for score in poll.scores)]
    for duel in poll.duels:
        pieces += [duel.a.name, duel.b.name]
    return [piece for piece in pieces if piece]


def texts(evidence: Evidence) -> list[str]:
    """Every piece of wording in the evidence, one string each."""
    poll = evidence.poll
    pieces = [poll.pollster, poll.sponsor, poll.fieldwork, poll.sample, evidence.source]
    pieces += [score.name for score in poll.scores]
    for duel in evidence.duels:
        pieces += [duel.a.name, duel.b.name, duel.pollster]
    for candidacy in evidence.candidacies:
        pieces += [candidacy.name, candidacy.party]
    for event in evidence.events:
        pieces += [event.date, event.title, event.description]
    for panel_poll in evidence.panel:
        pieces += panel_texts(panel_poll)
    return [piece for piece in pieces if piece]


def links(evidence: Evidence) -> list[str]:
    found = [evidence.link, evidence.poll.link, *(poll.link for poll in evidence.panel)]
    return [link for link in found if link]


def could_anchor_panel_poll(poll: PanelPoll) -> bool:
    """Say whether a panel poll's wording or link could show a juror betting odds or a forecast."""
    return any(could_anchor_text(text, "") for text in panel_texts(poll)) or (
        bool(poll.link) and could_anchor_text("", poll.link)
    )


def could_anchor(evidence: Evidence) -> bool:
    """Say whether any of it could show a juror betting odds or another juror's forecast."""
    return any(could_anchor_text(text, "") for text in texts(evidence)) or any(
        could_anchor_text("", link) for link in links(evidence)
    )
