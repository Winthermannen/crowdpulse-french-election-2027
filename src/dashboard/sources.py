"""The news sources, as SPEC.md describes them and as a recorded day counts them."""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from fetchers.news import Feed

ROW = re.compile(r"\| `(\w+)`: ([^|]+?) \| (\w+) \| ([^|]+?) \| `([^`]+)` \|")
CATEGORY = re.compile(r"\| \*\*([^*]+)\*\* \|")
SUMMARY = re.compile(
    r"(\d+) election headlines? from (\d+) sources?, published (\S+) to (\S+): (.+)", re.DOTALL
)
COUNT = re.compile(r"(\w+) (\d+)")


@dataclass(frozen=True)
class Source:
    """A news source as SPEC.md describes it, and as the fetcher reads it."""

    id: str
    name: str
    covers: str  # what the part of its name after the first comma says, may be empty
    category: str
    language: str
    lean: str
    feed: str

    @property
    def site(self) -> str:
        parts = urlsplit(self.feed)
        return f"{parts.scheme}://{parts.netloc}/"


@dataclass(frozen=True)
class News:
    """What a day's `news_summary` says the jury read."""

    headlines: int
    sources: int
    published: tuple[str, str]  # first and last date
    counts: list[tuple[str, int]]  # source id and headlines


def spec_sources(text: str) -> list[Source]:
    """Read the sources table in SPEC.md, in its order."""
    sources, category = [], ""
    for line in text.partition("### Sources")[2].partition("**Known gaps.**")[0].splitlines():
        if found := CATEGORY.match(line):
            category = found[1]
        elif found := ROW.match(line):
            name, _, covers = found[2].partition(", ")
            sources.append(Source(found[1], name, covers, category, found[3], found[4], found[5]))
    return sources


def known_sources(spec: str, feeds: tuple[Feed, ...]) -> list[Source]:
    """Return one source for each feed the fetcher reads, described by SPEC.md where it can be."""
    described = {source.id: source for source in spec_sources(spec)}
    return [
        described.get(feed.name)
        or Source(feed.name, feed.name, "", "Not in SPEC.md", "", "", feed.url)
        for feed in feeds
    ]


def read_summary(summary: str) -> News | None:
    """Read a `news_summary`, or return None if it has another form."""
    found = SUMMARY.fullmatch(summary)
    counts = [COUNT.fullmatch(part) for part in found[5].split(", ")] if found else []
    if not found or not all(counts):
        return None
    return News(
        int(found[1]), int(found[2]), (found[3], found[4]), [(c[1], int(c[2])) for c in counts]
    )
