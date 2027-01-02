"""Builds the dashboard page from the ledger. SPEC.md, "Dashboard", explains what it shows.

The page is one static file: its style, fonts and drawings are inside it.
"""

from base64 import b64encode
from collections.abc import Sequence
from datetime import date as Date
from html import escape
from itertools import pairwise
from pathlib import Path
from statistics import fmean

from dashboard.charts import (
    FORECASTERS,
    MARKS,
    Period,
    Track,
    gap_bar,
    gap_trend,
    highest,
    mark,
    scale_for,
    short,
    strip,
    strip_axis,
    tracks,
    trend,
    whole,
)
from dashboard.evidence import day_notes, is_pilot, poll_section, series_note, what_they_read
from dashboard.favourites import section as favourites_section
from dashboard.sources import Source, known_sources, read_summary
from fetchers.news import FEEDS
from jury.forecast import JuryReasons
from mcp_server.day_record import DayRecord, RecordError, read_records, records_beside, series_start
from mcp_server.divergence import THRESHOLD, Forecast, flag_divergences
from mcp_server.jury_notes import (
    MOVE,
    NotesError,
    jury_changes,
    moved_sharply,
    notes_beside,
    read_notes,
)
from mcp_server.ledger import LEDGER, LedgerError, Snapshot, read_snapshots
from scoreboard import mean_gap, points

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
SPEC = ROOT / "SPEC.md"
SITE = ROOT / "site"
TITLE = "CrowdPulse: 2027 French Presidential Election"
REPOSITORY = "https://github.com/Winthermannen/crowdpulse-french-election-2027"
LEADING = 0.10  # whoever has reached this with any forecaster is drawn on the larger scale
RECENT = 14  # recorded days that are listed without opening the earlier ones
PANEL, GUTTER, PER_ROW = 368, 28, 3  # the grid of charts, in pixels

UNSCORED = (
    '<p class="note">There is no winner and no Brier Score before the election: scoring needs the '
    "result, so it happens afterwards. A gap shows only that the jury and the crowd disagree, not "
    "who is right, so this page names no leader between them.</p>"
)
UNCHECKED = '<p class="note unchecked">Written by the AI models and not fact-checked.</p>'
HISTORY_NOTE = (
    "The list is the sources currently configured in the news fetcher. The ledger records only "
    "which sources fed a day, so a day that used a source since removed shows it as no longer "
    "configured, without a name or a link."
)


def main(output: Path = SITE, ledger: Path = LEDGER, spec: Path = SPEC) -> None:
    """Write `index.html` in the `output` folder, from the ledger, its notes, the day records and
    the sources."""
    try:
        days = read_snapshots(ledger)
        notes = read_notes(notes_beside(ledger))
        records = read_records(records_beside(ledger))
    except (LedgerError, NotesError, RecordError) as error:
        raise SystemExit(f"The dashboard is not built: {error}") from error
    sources = known_sources(spec.read_text(encoding="utf-8"), FEEDS)
    output.mkdir(parents=True, exist_ok=True)
    (output / "index.html").write_bytes(render(days, notes, sources, records).encode("utf-8"))


def render(
    days: list[Snapshot],
    notes: dict[Date, list[JuryReasons]],
    sources: list[Source],
    records: dict[Date, DayRecord] | None = None,
) -> str:
    records = records or {}
    sections = [_top(days, records)]
    if days:
        sections += [
            favourites_section(days, records),
            _today(days),
            _why(days, notes),
            _trend(days),
            _gap(days, records),
            _record(days, notes, sources, records),
        ]
        if records:
            sections.insert(3, poll_section(records))
    body = [
        MARKS,
        _masthead(bool(days), bool(records)),
        "<main>",
        *sections,
        _sources(sources),
        "</main>",
    ]
    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(TITLE)}</title>\n<style>\n{_style()}</style>\n</head>\n<body>\n"
        + "\n".join(body)
        + "\n</body>\n</html>\n"
    )


def _style() -> str:
    """Return the style sheet with the fonts inside it, so that the page requests nothing."""
    style = (HERE / "style.css").read_text(encoding="utf-8")
    for font in (HERE / "fonts").glob("*.woff2"):
        data = b64encode(font.read_bytes()).decode("ascii")
        style = style.replace(f"url(fonts/{font.name})", f"url(data:font/woff2;base64,{data})")
    return style


def _masthead(recorded: bool, poll: bool) -> str:
    links = "".join(
        f'<a href="#{name}">{label}</a>'
        for name, label in (
            ("favourites", "The favourites"),
            ("today", "Latest"),
            *((("poll", "The poll"),) if poll else ()),
            ("why", "The jury’s reasons"),
            ("trend", "Over time"),
            ("gap", "The gap"),
            ("record", "Every day"),
            ("sources", "Sources"),
        )
        if recorded or name == "sources"
    )
    return (
        f'<header><a class="wordmark" href="#top">CrowdPulse</a><nav>{links}</nav>'
        f'<a class="code" href="{REPOSITORY}">Code and data</a></header>'
    )


def _section(name: str, heading: str, *parts: str) -> str:
    return f'<section id="{name}"><h2>{heading}</h2>{"".join(parts)}</section>'


# --- The opening ---


def _top(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    return (
        '<section id="top"><div class="lede"><h1>Who will win the French presidency in 2027?</h1>'
        f"{_lede(days, records)}</div>{_forecasters(days, records)}</section>"
    )


def _lede(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    if not days:
        return f'<p class="answer">No day is recorded yet.</p>{UNSCORED}'
    day = days[-1]
    people = [forecast for forecast in day.forecasts if forecast.candidate != "Other"]
    favourite = max(people, key=lambda forecast: forecast.crowd_prob)
    split = max(people, key=lambda forecast: abs(forecast.diff))
    recorded = (
        f"1 day recorded, on {_long(day.date)}."
        if len(days) == 1
        else f"{len(days)} days recorded, from {_long(days[0].date)} to {_long(day.date)}."
    )
    return (
        f'<p class="asof">As of {_long(day.date)}</p>'
        f'<p class="answer">The crowd gives {_who(favourite.candidate)} a&nbsp;'
        f"<strong>{escape(whole(favourite.crowd_prob))}</strong>&nbsp;chance. <span>Claude says&nbsp;"
        f"<strong>{escape(whole(favourite.ai_claude))}</strong>, DeepSeek&nbsp;"
        f"<strong>{escape(whole(favourite.ai_deepseek))}</strong>.</span></p>"
        f'<p class="split">Crowd and jury are furthest apart on {_who(split.candidate)}: '
        f"{escape(whole(split.crowd_prob))} from the crowd, {escape(whole(split.ai_avg))} from "
        f'the jury.</p><p class="recorded">{recorded}</p>'
        f"{series_note(records, _earlier(days, records))}"
    )


def _forecasters(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    news = read_summary(days[-1].news_summary) if days else None
    headlines = (
        f"the same {news.headlines} election headlines" if news else "the same election headlines"
    )
    read = what_they_read(records.get(days[-1].date) if days else None, headlines)
    return (
        f'<dl class="forecasters"><div><dt>{mark("crowd")}The crowd</dt>'
        "<dd>People who bet money on the result at Polymarket. Their prices give the chances.</dd></div>"
        f"<div><dt>{mark('claude')}Claude</dt>"
        "<dd>An AI model by Anthropic in the US. The first juror.</dd></div>"
        f"<div><dt>{mark('deepseek')}DeepSeek</dt>"
        "<dd>An AI model by DeepSeek in China. The second juror.</dd></div>"
        f'<div class="rule"><dt>The rule</dt><dd>Both jurors read {read}. Neither sees the '
        "crowd’s odds or the other’s answer.</dd></div></dl>"
    )


# --- The latest day ---


def _today(days: list[Snapshot]) -> str:
    day = days[-1]
    scale = scale_for(highest(day.forecasts))
    rows = "".join(
        f'<tr><th scope="row">{_name(f.candidate)}</th><td class="plot">{strip(f, scale)}</td>'
        f"<td>{f.crowd_prob:.1%}</td><td>{f.ai_claude:.1%}</td><td>{f.ai_deepseek:.1%}</td>"
        f'<td class="average">{f.ai_avg:.1%}</td></tr>'
        for f in _by_crowd(day)
    )
    heads = "".join(
        f'<th scope="col">{mark(name)}{label}</th>' for name, (label, _) in FORECASTERS.items()
    )
    return _section(
        "today",
        "Three forecasts, one scale",
        f'<p class="intro">Each candidate’s chance of becoming president, on {_long(day.date)}. '
        "The longer the grey line, the more the three disagree.</p>",
        f'<table class="standings"><thead><tr><th scope="col">Candidate</th>'
        f'<th class="plot">{strip_axis(scale)}</th>{heads}'
        f'<th scope="col">AI jury</th></tr></thead><tbody>{rows}</tbody></table>'
        '<p class="note">The AI jury is the average of Claude and DeepSeek.</p>',
        UNSCORED,
    )


# --- The jurors' reasons ---


def _why(days: list[Snapshot], notes: dict[Date, list[JuryReasons]]) -> str:
    heading = "Why the jury sees it this way"
    previous, day = [None, *days][-2:]
    intro = (
        '<p class="intro">Each juror explains its own number for the jury’s three highest named '
        f"candidates, and for any that moved by more than {MOVE * 100:g} points in the jury’s "
        "average since the previous recorded day.</p>"
    )
    if day.date not in notes:
        missing = (
            f'<p class="empty">No reasons are recorded for {_long(day.date)}. The jurors give '
            "them with their next forecast.</p>"
        )
        return _section("why", heading, intro, missing)
    return _section("why", heading, intro, _reasons(day, previous, notes[day.date]))


def _reasons(day: Snapshot, previous: Snapshot | None, notes: list[JuryReasons]) -> str:
    """The reasons recorded for one day, each beside the odds it explains."""
    if not notes:
        return ""
    forecasts = {forecast.candidate: forecast for forecast in day.forecasts}
    changes = jury_changes(day, previous)
    return UNCHECKED + "".join(
        _argument(
            forecasts[note.candidate],
            note,
            _change(changes[note.candidate], previous.date)
            if previous and note.candidate in changes
            else "",
        )
        for note in notes
        if note.candidate in forecasts
    )


def _argument(forecast: Forecast, note: JuryReasons, change: str) -> str:
    quotes = ""
    for name, reason in (("claude", note.claude), ("deepseek", note.deepseek)):
        label, read = FORECASTERS[name]
        quotes += (
            f"<div><h4>{mark(name)}{label} <strong>{escape(whole(read(forecast)))}</strong></h4>"
            f"{_quote(reason)}</div>"
        )
    return (
        f'<article class="argument"><div class="subject"><h3>{_name(forecast.candidate)}</h3>'
        f'<p class="odds"><strong>{forecast.ai_avg:.1%}</strong> AI jury</p>'
        f'<p class="aside">{forecast.crowd_prob:.1%} crowd</p>{change}</div>{quotes}</article>'
    )


def _quote(reason: str) -> str:
    if not reason:
        return '<p class="unusable">No usable reason given.</p>'
    return f"<blockquote>{escape(reason)}</blockquote>"


def _change(change: float, since: Date) -> str:
    size = f"{abs(change) * 100:.1f}"
    if size == "0.0":
        return f'<p class="change">No change since {short(since)}</p>'
    sharp = " sharp" if moved_sharply(change) else ""
    direction = "Up" if change > 0 else "Down"
    return f'<p class="change{sharp}">{direction} {size} points since {short(since)}</p>'


# --- Over time ---


def _trend(days: list[Snapshot]) -> str:
    period = (days[0].date, days[-1].date)
    found = tracks(days)
    peaks = {name: highest([forecast for _, forecast in track]) for name, track in found.items()}
    order = sorted(found, key=peaks.__getitem__, reverse=True)
    leading = [name for name in order if peaks[name] >= LEADING]
    others = [name for name in order if peaks[name] < LEADING]
    parts = ['<p class="intro">The crowd and both jurors on the same axes, one chart for each '
             "candidate. "]  # fmt: skip
    parts.append(
        "This is the first day, so there are only points: the lines start with the second "
        "recorded day.</p>"
        if len(days) == 1
        else "Point at a day to read its numbers. A pale line bridges days without a record.</p>"
    )
    if leading:
        parts.append(_panels(leading, found, max(map(peaks.get, leading)), period))
    if others:
        if leading:
            parts.append(
                "<h3>Below 10% so far</h3><p>No forecaster has given them 10%. Their charts "
                "share a smaller scale, so small moves show.</p>"
            )
        parts.append(_panels(others, found, max(map(peaks.get, others)), period))
    return _section("trend", "The race over time", *parts)


def _panels(names: list[str], found: dict[str, Track], peak: float, period: Period) -> str:
    """A grid of charts on one scale."""
    scale = scale_for(peak)
    first = 1 + -len(names) % PER_ROW if peak >= LEADING else 1  # widened to fill the last row
    widths = [first, *[1] * (len(names) - 1)]
    figures = "".join(
        f'<figure class="span-{width}"><figcaption>{_name(name)}'
        f"{_until(found[name][-1][0], period)}</figcaption>"
        f"{trend(found[name], scale, period, width * PANEL + (width - 1) * GUTTER)}</figure>"
        for name, width in zip(names, widths)
    )
    return f'<div class="panels">{figures}</div>'


def _until(last: Date, period: Period) -> str:
    """Say so when a candidate is no longer recorded, because the chart ends early."""
    return f' <span class="until">last recorded on {_long(last)}</span>' if last < period[1] else ""


# --- The gap ---


def _gap(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    day = days[-1]
    period = (days[0].date, day.date)
    found = tracks(days)
    reach = max(abs(f.diff) for past in days for f in past.forecasts)
    reach = max(reach, THRESHOLD * 2) * 1.05
    flagged = len(flag_divergences(day.forecasts))
    rows = "".join(
        f'<tr><th scope="row">{_name(f.candidate)}</th>'
        f"<td>{gap_bar(f.diff, reach)}</td><td>{_signed(f'{f.diff * 100:+z.1f}')}</td>"
        f"<td>{gap_trend(found[f.candidate], period)}</td></tr>"
        for f in sorted(day.forecasts, key=lambda f: abs(f.diff), reverse=True)
    )
    return _section(
        "gap",
        "Where the jury and the crowd part",
        f'<p class="intro">The gap is the jury’s average minus the crowd. On {_long(day.date)}, '
        f"{flagged} of {len(day.forecasts)} candidates are at or past the alert line of "
        f"{THRESHOLD * 100:g} percentage points. It is dashed for that day, and shaded over time, where each "
        "candidate has a scale of its own.</p>",
        '<table class="gaps"><thead><tr><th scope="col">Candidate</th><th scope="col">'
        '<span class="sides"><span>Crowd higher</span><span>Jury higher</span></span></th>'
        '<th scope="col">Points</th><th scope="col">Over time</th></tr></thead>'
        f"<tbody>{rows}</tbody></table>",
        f'<p class="note">Over {_counted(days, records)} and all candidates, the mean gap is '
        f"{fmean(map(mean_gap, _series(days, records))):.2f} points, ignoring the sign.</p>",
    )


# --- Every recorded day ---


def _earlier(days: list[Snapshot], records: dict[Date, DayRecord]) -> int:
    """How many recorded days come before the series."""
    start = series_start(records)
    return sum(start is not None and day.date < start for day in days)


def _series(days: list[Snapshot], records: dict[Date, DayRecord]) -> list[Snapshot]:
    """The days that count: those of the series, or all of them until it has started."""
    start = series_start(records)
    return [day for day in days if start is not None and day.date >= start] or days


def _counted(days: list[Snapshot], records: dict[Date, DayRecord]) -> str:
    counted = _series(days, records)
    if len(counted) == len(days):
        return "all recorded days"
    count = f"{len(counted)} {'day' if len(counted) == 1 else 'days'}"
    return f"the {count} of the series, without the pilot,"


def _record(
    days: list[Snapshot],
    notes: dict[Date, list[JuryReasons]],
    sources: list[Source],
    records: dict[Date, DayRecord],
) -> str:
    entries = [
        _day(day, previous, notes.get(day.date, []), sources, records, latest=day is days[-1])
        for previous, day in pairwise([None, *days])
    ][::-1]
    earlier = "".join(entries[RECENT:])
    if earlier:
        count = len(entries) - RECENT
        earlier = (
            f'<details class="earlier"><summary>{count} earlier '
            f"{'day' if count == 1 else 'days'}</summary>{earlier}</details>"
        )
    return _section(
        "record",
        "Every recorded day",
        '<p class="intro">Each juror’s own answer, the jury’s average and the gap in percentage '
        "points, the latest day first.</p>",
        *entries[:RECENT],
        earlier,
    )


def _day(
    day: Snapshot,
    previous: Snapshot | None,
    notes: list[JuryReasons],
    sources: list[Source],
    records: dict[Date, DayRecord],
    latest: bool,
) -> str:
    rows = "".join(
        f'<tr><th scope="row">{_name(f.candidate)}</th><td>{f.crowd_prob:.2%}</td>'
        f"<td>{f.ai_claude:.2%}</td><td>{f.ai_deepseek:.2%}</td><td>{f.ai_avg:.2%}</td>"
        f"<td>{_signed(points(f.diff))}</td></tr>"
        for f in _by_crowd(day)
    )
    heads = "".join(
        f'<th scope="col">{label}</th>'
        for label in ("Candidate", "Crowd", "Claude", "DeepSeek", "AI jury", "Gap")
    )
    reasons = "" if latest else _reasons(day, previous, notes)  # the latest have their own section
    pilot = is_pilot(day.date, records)
    tag = ' <span class="pilot">pilot, news only</span>' if pilot else ""
    start = series_start(records)
    first = ' <span class="pilot">start of the series</span>' if day.date == start else ""
    return (
        f'<details id="day-{day.date}"{" open" if latest else ""}><summary>'
        f'<span class="date">{_long(day.date)}</span> <span class="mean">mean gap '
        f"{mean_gap(day):.2f} points</span>{tag}{first}</summary>"
        f'<table class="figures"><thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table>'
        f'{reasons}<p class="note">News: {_news(day.news_summary, sources)}</p>'
        f"{day_notes(records.get(day.date), pilot, REPOSITORY)}</details>"
    )


def _news(summary: str, sources: list[Source]) -> str:
    """Say which sources fed the day. A summary in another form is shown as it was recorded."""
    news = read_summary(summary)
    if news is None:
        return escape(summary)
    names = {source.id: source.name for source in sources}
    listed = ", ".join(
        f'<a href="#source-{id}">{escape(names[id])}</a> {count}'
        if id in names
        else f"{escape(id)} {count} (no longer configured)"
        for id, count in news.counts
    )
    first, last = map(escape, news.published)
    return (
        f"{news.headlines} election headlines from {news.sources} sources, published {first} "
        f"to {last}: {listed}"
    )


# --- The sources ---


def _sources(sources: list[Source]) -> str:
    rows, category = [], None
    for source in sources:
        if source.category != category:
            category = source.category
            rows.append(
                f'<tr class="category"><th colspan="5" scope="colgroup">{escape(category)}</th></tr>'
            )
        rows.append(
            f'<tr id="source-{source.id}"><td><a href="{escape(source.site)}">{escape(source.name)}'
            f"</a></td><td>{escape(source.covers)}</td><td>{escape(source.language)}</td>"
            f'<td>{escape(source.lean)}</td><td><a href="{escape(source.feed)}">feed</a></td></tr>'
        )
    heads = "".join(
        f'<th scope="col">{label}</th>'
        for label in ("Source", "Covers", "Language", "Lean", "Feed")
    )
    return _section(
        "sources",
        "What the jury reads",
        f'<p class="intro">{len(sources)} news sources feed the jury. The lean is the project’s own '
        "judgement, not the outlet’s claim.</p>",
        f'<table class="sources"><thead><tr>{heads}</tr></thead><tbody>{"".join(rows)}</tbody>'
        f'</table><p class="note">{escape(HISTORY_NOTE)}</p>',
    )


# --- Words ---


def _by_crowd(day: Snapshot) -> Sequence[Forecast]:
    return sorted(day.forecasts, key=lambda forecast: forecast.crowd_prob, reverse=True)


def _name(candidate: str) -> str:
    """The surname carries the weight, as on a French ballot paper."""
    given, _, surname = candidate.partition(" ")
    if not surname:
        return f"<b>{escape(candidate)}</b>"
    return f'<span class="given">{escape(given)}</span> <b>{escape(surname)}</b>'


def _who(candidate: str) -> str:
    """The candidate in a sentence, kept on one line."""
    return f'<strong class="who">{escape(candidate)}</strong>'


def _signed(number: str) -> str:
    return number.replace("-", "−")


def _long(date: Date) -> str:
    return f"{date.day} {date:%B %Y}"
