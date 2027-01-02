"""Fixed example briefings (SPEC.md, "The prompt"), which `template_hash` renders to identify the prompt's wording.

Every branch of the prompt's wording is in one of them: a poll with and without its optional
parts, each kind of fact, a panel poll with and without run-offs and a sponsor, public attention
that flags nobody, somebody or cannot be read. The content is made up and never changes. Change
it, or any wording that it shows, only together with `PROMPT_VERSION`.
"""

from datetime import UTC, date, datetime

from fetchers.attention import Attention, Flagged
from fetchers.evidence import (
    CalendarEvent,
    Candidacy,
    Duel,
    Evidence,
    Matchup,
    PanelPoll,
    Poll,
    Score,
)
from fetchers.news import Headline
from jury.briefing import Briefing

CANDIDATES = ("Alice Martin", "Bruno Durand", "Other")
TODAY = date(2027, 1, 15)

_FULL = Evidence(
    source="Example source",
    link="https://example.test/polls",
    poll=Poll(
        pollster="Pollster A",
        sponsor="Newspaper A",
        published=date(2027, 1, 10),
        fieldwork="5-8 January 2027",
        sample="1,000 registered voters",
        scores=(Score("Alice Martin", 31.0), Score("Bruno Durand", 17.5)),
        link="https://example.test/notice-a.pdf",
    ),
    duels=(Duel(Score("Martin", 52.0), Score("Durand", 48.0), "Pollster A", date(2027, 1, 10)),),
    candidacies=(
        Candidacy("Alice Martin", "Party A", "declared"),
        Candidacy("Carol Petit", "Party B", "primary"),
        Candidacy("Bruno Durand", "", "likely"),
        Candidacy("Denis Roux", "", "withdrawn"),
    ),
    events=(
        CalendarEvent("5 January 2027", date(2027, 1, 5), "A past event", "", False),
        CalendarEvent("4 March 2027", date(2027, 3, 4), "An event to come", "Its details.", True),
    ),
    checked=date(2027, 1, 9),
    panel=(
        PanelPoll(
            "Pollster A",
            "Newspaper A",
            date(2027, 1, 10),
            (Score("Martin", 31.0), Score("Durand", 17.5), Score("Petit", 9.0)),
            (Matchup(Score("Martin", 52.0), Score("Durand", 48.0)),),
            "https://example.test/notice-a.pdf",
        ),
        PanelPoll(
            "Pollster B",
            "",
            date(2027, 1, 15),
            (Score("Martin", 29.5), Score("Durand", 18.0)),
            (),
            "",
        ),
    ),
)
_BARE = Evidence(
    source="Example source",
    link="https://example.test/polls",
    poll=Poll(
        pollster="Pollster A",
        sponsor="",
        published=date(2027, 1, 15),
        fieldwork="",
        sample="",
        scores=(Score("Alice Martin", 31.0),),
        link="",
    ),
    duels=(),
    candidacies=(),
    events=(),
    checked=None,
)
_HEADLINES = (
    Headline(
        title="A headline",
        summary="Its summary.",
        source="outlet-a",
        link="https://example.test/a",
        published=datetime(2027, 1, 14, 9, tzinfo=UTC),
    ),
    Headline(
        title="A headline without a summary",
        summary="",
        source="outlet-b",
        link="https://example.test/b",
        published=datetime(2027, 1, 13, 18, tzinfo=UTC),
    ),
)

EXAMPLES = (
    Briefing(TODAY, _HEADLINES, _FULL, Attention((Flagged("Bruno Durand", 2.5),))),
    Briefing(TODAY, (), _BARE, Attention()),
    Briefing(TODAY, _HEADLINES[:1], _BARE, Attention((), ("Alice Martin", "Bruno Durand"))),
    Briefing(
        TODAY,
        _HEADLINES[:1],
        _BARE,
        Attention((Flagged("Alice Martin", 20.0),), ("Bruno Durand",)),
    ),
)
