"""Builds the dashboard page from the ledger: `python -m dashboard`.

SPEC.md, "Dashboard", explains what it shows. The page is one static file with inline SVG charts.
"""

import re
from dataclasses import dataclass
from datetime import date as Date
from html import escape
from math import ceil
from pathlib import Path
from statistics import fmean
from urllib.parse import urlsplit

from fetchers.news import FEEDS, Feed
from mcp_server.divergence import THRESHOLD
from scoreboard import mean_gap, points
from mcp_server.ledger import LEDGER, LedgerError, Snapshot, read_snapshots

ROOT = Path(__file__).parents[1]
SPEC = ROOT / "SPEC.md"
SITE = ROOT / "site"
TITLE = "CrowdPulse: 2027 French Presidential Election"
REPOSITORY = "https://github.com/Winthermannen/crowdpulse-french-election-2027"

UNSCORED = (
    "There is no winner and no Brier Score before the election: scoring needs the result, so it "
    "happens afterwards. A gap shows only that the jury and the crowd disagree, not who is right, "
    "so this page names no leader between them."
)
HISTORY_NOTE = (
    "The list is the sources currently configured in the news fetcher. The ledger records only "
    "which sources fed a day, so a day that used a source since removed shows it as no longer "
    "configured, without a name or a link."
)
SUMMARY = re.compile(
    r"(\d+) election headlines? from (\d+) sources?, published (\S+) to (\S+): (.+)", re.DOTALL
)
COUNT = re.compile(r"(\w+) (\d+)")
ROW = re.compile(r"\| `(\w+)`: ([^|]+?) \| (\w+) \| ([^|]+?) \| `([^`]+)` \|")
CATEGORY = re.compile(r"\| \*\*([^*]+)\*\* \|")

STYLE = """\
body { font: 15px/1.5 system-ui, sans-serif; margin: 0 auto; max-width: 1100px; padding: 1.5rem; \
color: #1b1f24; }
h1 { margin-bottom: 0; } h2 { margin-top: 2.5rem; border-bottom: 1px solid #d0d7de; }
table { border-collapse: collapse; width: 100%; } th, td { padding: 0.2rem 0.6rem; \
border-bottom: 1px solid #eaeef2; text-align: right; font-variant-numeric: tabular-nums; }
th:first-child, td:first-child, .left th, .left td { text-align: left; }
.note { background: #f6f8fa; border-left: 4px solid #8c959f; padding: 0.5rem 1rem; }
.charts { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 1rem; }
svg { max-width: 100%; height: auto; } svg text { font-size: 11px; fill: #57606a; }
.crowd { stroke: #0969da; fill: #0969da; } .jury { stroke: #bc4c00; fill: #bc4c00; }
polyline { fill: none; stroke-width: 2; } .axis { stroke: #d0d7de; fill: none; }
.alert-line { stroke: #cf222e; stroke-dasharray: 5 4; fill: none; }
.key { display: inline-block; width: 0.9em; height: 0.9em; margin: 0 0.3em 0 1em; }
"""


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


def main(output: Path = SITE, ledger: Path = LEDGER, spec: Path = SPEC) -> None:
    """Write `index.html` in the `output` folder, from the ledger and the source list."""
    try:
        days = read_snapshots(ledger)
    except LedgerError as error:
        raise SystemExit(f"The dashboard is not built: {error}") from error
    sources = known_sources(spec.read_text(encoding="utf-8"), FEEDS)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_bytes(render(days, sources).encode("utf-8"))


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
        described.get(feed.name) or Source(feed.name, feed.name, "", "Not in SPEC.md", "", "", feed.url)
        for feed in feeds
    ]


def render(days: list[Snapshot], sources: list[Source]) -> str:
    names = sorted({forecast.candidate for day in days for forecast in day.forecasts})
    body = [
        f"<h1>{escape(TITLE)}</h1>",
        f'<p>Crowd against AI jury. <a href="{REPOSITORY}">Source code and data</a></p>',
        f'<p class="note">{escape(UNSCORED)}</p>',
        _overview(days),
        _charts(days, names),
        _gaps(days, names),
        _day_sections(days, sources),
        _sources(sources),
    ]
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(TITLE)}</title>\n<style>\n{STYLE}</style>\n</head>\n<body>\n"
        + "\n".join(body)
        + "\n</body>\n</html>\n"
    )


def _overview(days: list[Snapshot]) -> str:
    if not days:
        return "<p>No day is recorded yet.</p>"
    if len(days) == 1:
        return f"<p>1 day recorded, on {days[0].date}.</p>"
    return f"<p>{len(days)} days recorded, from {days[0].date} to {days[-1].date}.</p>"


def _charts(days: list[Snapshot], names: list[str]) -> str:
    head = "<h2>Chance of winning over time</h2>"
    if not days:
        return head + "<p>Nothing to draw yet.</p>"
    intro = (
        '<p>The crowd is Polymarket; the jury is the average of Claude, Gemini and DeepSeek. '
        '<span class="key crowd"></span>Crowd<span class="key jury"></span>AI jury</p>'
    )
    return head + intro + '<div class="charts">' + "".join(_candidate(days, n) for n in names) + "</div>"


def _candidate(days: list[Snapshot], name: str) -> str:
    crowd = [(day.date, _forecast(day, name).crowd_prob * 100) for day in days]
    jury = [(day.date, _forecast(day, name).ai_avg * 100) for day in days]
    top = max(value for _, value in crowd + jury)
    chart = _chart([("crowd", crowd), ("jury", jury)], days, 0, max(top * 1.1, 1), "%", [])
    return f"<div><h3>{escape(name)}</h3>{chart}</div>"


def _gaps(days: list[Snapshot], names: list[str]) -> str:
    head = "<h2>Gap between the jury and the crowd</h2>"
    if not days:
        return head + "<p>Nothing to draw yet.</p>"
    line = THRESHOLD * 100
    series = [
        (name, [(day.date, _forecast(day, name).diff * 100) for day in days])
        for name in names
    ]
    reach = ceil(max(line + 1, max(abs(value) for _, line_points in series for _, value in line_points)))
    chart = _chart(series, days, -reach, reach, " points", [line, -line], colours=True)
    mean = fmean(map(mean_gap, days))
    legend = "".join(
        f'<span class="key" style="background:{_colour(i, len(names))}"></span>{escape(name)}'
        for i, name in enumerate(names)
    )
    return (
        f"{head}<p>The gap is the jury's average minus the crowd, in percentage points. The red "
        f"dashed lines mark the alert: {line:g} percentage points, up or down. The mean gap over "
        f"the candidates, ignoring the sign, is {mean:.2f} points over all recorded days.</p>"
        f"{chart}<p>{legend}</p>"
    )


def _chart(series, days, low, high, unit, marks, colours=False) -> str:
    """Draw lines of (date, value) points, each series in a class of its own."""
    width, height, left, right, top, bottom = 520, 190, 44, 12, 10, 24
    first, last = days[0].date, days[-1].date
    span = (last - first).days

    def x(date: Date) -> float:
        share = (date - first).days / span if span else 0.5
        return left + share * (width - left - right)

    def y(value: float) -> float:
        return top + (high - value) / (high - low) * (height - top - bottom)

    parts = [f'<svg viewBox="0 0 {width} {height}" role="img">']
    for value in (low, 0.0, high) if low < 0 else (low, high):
        parts.append(
            f'<line class="axis" x1="{left}" x2="{width - right}" y1="{y(value):.1f}" '
            f'y2="{y(value):.1f}"/><text x="{left - 4}" y="{y(value) + 4:.1f}" '
            f'text-anchor="end">{value:.3g}</text>'
        )
    for mark in marks:
        parts.append(
            f'<line class="alert-line" x1="{left}" x2="{width - right}" y1="{y(mark):.1f}" '
            f'y2="{y(mark):.1f}"/><text x="{width - right}" y="{y(mark) - 3:.1f}" '
            f'text-anchor="end">{mark:+g}</text>'
        )
    ends = [(first, "start"), (last, "end")] if span else [(first, "middle")]
    for date, anchor in ends:
        parts.append(f'<text x="{x(date):.1f}" y="{height - 6}" text-anchor="{anchor}">{date}</text>')
    for index, (name, points) in enumerate(series):
        colour = _colour(index, len(series))
        css = "" if colours else f' class="{name}"'
        coordinates = " ".join(f"{x(d):.1f},{y(v):.1f}" for d, v in points)
        fill = f' style="fill:{colour};stroke:{colour}"' if colours else ""
        if len(points) > 1:
            stroke = f' style="stroke:{colour}"' if colours else ""
            parts.append(f'<polyline{css}{stroke} points="{coordinates}"/>')
        for d, v in points:
            parts.append(
                f'<circle{css}{fill} cx="{x(d):.1f}" cy="{y(v):.1f}" r="3">'
                f"<title>{escape(name if colours else "")} {d}: {v:.2f}{unit}</title></circle>"
            )
    return "".join(parts) + "</svg>"


def _colour(index: int, count: int) -> str:
    """Spread the hues over the series, so that no two share a colour."""
    return f"hsl({index * 360 // count}, 65%, 42%)"


def _day_sections(days: list[Snapshot], sources: list[Source]) -> str:
    head = (
        "<h2>Every recorded day</h2><p>Each juror's own answer, the jury's average (the mean of "
        "the three) and the gap in percentage points. The latest day comes first.</p>"
    )
    if not days:
        return head + "<p>No day is recorded yet.</p>"
    return head + "".join(_day(day, sources) for day in reversed(days))


def _day(day: Snapshot, sources: list[Source]) -> str:
    rows = "".join(
        f"<tr><td>{escape(f.candidate)}</td><td>{f.crowd_prob:.2%}</td><td>{f.ai_claude:.2%}</td>"
        f"<td>{f.ai_gemini:.2%}</td><td>{f.ai_deepseek:.2%}</td><td>{f.ai_avg:.2%}</td>"
        f"<td>{points(f.diff)}</td></tr>"
        for f in sorted(day.forecasts, key=lambda f: f.crowd_prob, reverse=True)
    )
    return (
        f'<section id="day-{day.date}"><h3>{day.date}</h3>'
        f"<table><tr><th>Candidate</th><th>Crowd</th><th>Claude</th><th>Gemini</th>"
        f"<th>DeepSeek</th><th>AI jury</th><th>Gap</th></tr>{rows}</table>"
        f"<p>News: {_news(day.news_summary, sources)}</p></section>"
    )


def _news(summary: str, sources: list[Source]) -> str:
    """Say which sources fed the day. A summary in another form is shown as it was recorded."""
    found = SUMMARY.fullmatch(summary)
    counts = [COUNT.fullmatch(part) for part in found[5].split(", ")] if found else [None]
    if not found or not all(counts):
        return escape(summary)
    names = {source.id: source.name for source in sources}
    listed = ", ".join(
        f'<a href="#source-{count[1]}">{escape(names[count[1]])}</a> {count[2]}'
        if count[1] in names
        else f"{escape(count[1])} {count[2]} (no longer configured)"
        for count in counts
    )
    return (
        f"{found[1]} election headlines from {found[2]} sources, published {escape(found[3])} "
        f"to {escape(found[4])}: {listed}"
    )


def _sources(sources: list[Source]) -> str:
    out = [
        f"<h2>News sources</h2><p>{len(sources)} sources feed the jury. {escape(HISTORY_NOTE)} "
        "The lean is the project's own judgement, not the outlet's claim.</p>"
    ]
    category = None
    for source in sources:
        if source.category != category:
            if category is not None:
                out.append("</table>")
            category = source.category
            out.append(
                f'<h3>{escape(category)}</h3><table class="left"><tr><th>Source</th><th>Covers</th>'
                "<th>Language</th><th>Lean</th><th>Feed</th></tr>"
            )
        out.append(
            f'<tr id="source-{source.id}"><td><a href="{escape(source.site)}">{escape(source.name)}'
            f"</a></td><td>{escape(source.covers or source.category)}</td><td>{escape(source.language)}</td>"
            f'<td>{escape(source.lean)}</td><td><a href="{escape(source.feed)}">feed</a></td></tr>'
        )
    return "".join(out) + "</table>"


def _forecast(day: Snapshot, name: str):
    return next(forecast for forecast in day.forecasts if forecast.candidate == name)


if __name__ == "__main__":
    main()
