"""The dashboard's drawings, as inline SVG and HTML. SPEC.md, "Dashboard", says what they show.

The crowd, Claude and DeepSeek have one colour and one shape everywhere: `MARKS` and style.css.
Every probability goes in as a share from 0 to 1.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date as Date
from datetime import timedelta
from html import escape
from itertools import pairwise
from math import ceil

from mcp_server.divergence import THRESHOLD, Forecast
from mcp_server.ledger import Snapshot

Track = list[tuple[Date, Forecast]]  # one candidate's recorded days, oldest first
Period = tuple[Date, Date]  # the first and the last recorded day

FORECASTERS = {
    "crowd": ("Crowd", lambda forecast: forecast.crowd_prob),
    "claude": ("Claude", lambda forecast: forecast.ai_claude),
    "deepseek": ("DeepSeek", lambda forecast: forecast.ai_deepseek),
}
# Drawn once per page, around the point (0, 0). The white edge keeps marks apart that overlap.
MARKS = """\
<svg class="defs" aria-hidden="true"><defs>
<symbol id="mark-crowd" viewBox="-10 -10 20 20" overflow="visible">\
<rect x="-3.5" y="-9" width="7" height="18" rx="1.5"/></symbol>
<symbol id="mark-claude" viewBox="-10 -10 20 20" overflow="visible">\
<circle r="6.5"/></symbol>
<symbol id="mark-deepseek" viewBox="-10 -10 20 20" overflow="visible">\
<rect x="-5.5" y="-5.5" width="11" height="11" rx="1" transform="rotate(45)"/></symbol>
</defs></svg>"""

SHORTEST = 21  # days on the time axis: a young chart leaves room for the days to come
HEIGHT, TOP, BOTTOM, LEFT = 222, 22, 26, 38
LABELS = 122  # width of the labels beside the last day
MARGIN = 18  # at least this much is left on the right, for half of a date
LABEL_GAP = 17  # between the labels at the end of the lines
STEPS = (7, 14, 28, 56, 112)  # days between two dates on the axis


@dataclass(frozen=True)
class Scale:
    """A probability axis from 0 to `top`, with a line at every `step`."""

    top: float
    step: float

    @property
    def ticks(self) -> list[float]:
        return [index * self.step for index in range(round(self.top / self.step) + 1)]

    def percent(self, value: float) -> float:
        """Where `value` is on the axis, from 0 to 100."""
        return value / self.top * 100


def scale_for(highest: float) -> Scale:
    """Return the smallest tidy axis that holds `highest`."""
    for largest, step in ((0.05, 0.01), (0.1, 0.02), (0.2, 0.05), (0.6, 0.1), (1, 0.2)):
        if highest <= largest:
            break
    return Scale(max(ceil(highest / step - 1e-9), 2) * step, step)


def highest(forecasts: Sequence[Forecast]) -> float:
    return max(read(forecast) for forecast in forecasts for _, read in FORECASTERS.values())


def mark(forecaster: str) -> str:
    """The forecaster's sign, to set beside its name or number."""
    return (
        f'<svg class="mark {forecaster}" viewBox="-10 -10 20 20" aria-hidden="true">'
        f'<use href="#mark-{forecaster}" x="-10" y="-10" width="20" height="20"/></svg>'
    )


def strip(forecast: Forecast, scale: Scale) -> str:
    """One candidate's three probabilities on one horizontal axis."""
    places = {name: scale.percent(read(forecast)) for name, (_, read) in FORECASTERS.items()}
    low, high = min(places.values()), max(places.values())
    spots = "".join(
        f'<span class="spot {name}" style="left:{place:.2f}%">{mark(name)}</span>'
        for name, place in places.items()
    )
    return (
        f'<div class="strip" style="--lines:{len(scale.ticks) - 1}" aria-hidden="true">'
        f'<span class="range" style="left:{low:.2f}%;width:{high - low:.2f}%"></span>{spots}</div>'
    )


def strip_axis(scale: Scale) -> str:
    return (
        '<div class="strip-axis" aria-hidden="true">'
        + "".join(
            f'<span style="left:{scale.percent(tick):.2f}%">{tick:.0%}</span>'
            for tick in scale.ticks
        )
        + "</div>"
    )


def trend(track: Track, scale: Scale, period: Period, width: int) -> str:
    """One candidate's chance according to the crowd and to each juror, over the period."""
    last, latest = track[-1]
    elapsed = (last - period[0]).days / _span(period)
    # A young chart has room for the labels inside the plot. Later they need their own margin.
    right = width - MARGIN
    if LEFT + 6 + elapsed * (right - LEFT - 6) > width - LABELS:
        right = width - LABELS

    def x(date: Date) -> float:
        return LEFT + 6 + (date - period[0]).days / _span(period) * (right - LEFT - 6)

    def y(value: float) -> float:
        return TOP + (1 - value / scale.top) * (HEIGHT - TOP - BOTTOM)

    parts = [
        f'<line class="grid" x1="{LEFT}" x2="{right}" y1="{y(tick):.1f}" y2="{y(tick):.1f}"/>'
        f'<text class="tick" x="{LEFT - 6}" y="{y(tick) + 4:.1f}" text-anchor="end">{tick:.0%}</text>'
        for tick in scale.ticks
    ]
    for date in _dates(period, 6 if width > 500 else 3):
        parts.append(
            f'<line class="notch" x1="{x(date):.1f}" x2="{x(date):.1f}" y1="{y(0):.1f}" '
            f'y2="{y(0) + 5:.1f}"/><text class="tick" x="{x(date):.1f}" y="{HEIGHT - 6}" '
            f'text-anchor="middle">{short(date)}</text>'
        )
    for name, (_, read) in FORECASTERS.items():
        parts.append(_line(name, [(date, x(date), y(read(forecast))) for date, forecast in track]))
    end = x(last)
    values = {name: read(latest) for name, (_, read) in FORECASTERS.items()}
    labels = _spread({name: y(value) for name, value in values.items()})
    for name, value in values.items():
        parts.append(
            f'<line class="leader {name}" x1="{end + 9:.1f}" y1="{y(value):.1f}" '
            f'x2="{end + 21:.1f}" y2="{labels[name]:.1f}"/>'
            f'<text class="label" x="{end + 25:.1f}" y="{labels[name] + 4:.1f}">'
            f"{FORECASTERS[name][0]} <tspan>{escape(whole(value))}</tspan></text>"
        )
    for name, value in values.items():
        parts.append(
            f'<use class="{name}" href="#mark-{name}" x="{end - 8:.1f}" y="{y(value) - 8:.1f}" '
            'width="16" height="16"/>'
        )
    if len(track) > 1:
        parts.append(_readouts([(x(date), date, forecast) for date, forecast in track], y(0)))
    spoken = escape(f"{latest.candidate}, {_reading(last, latest)}")
    return (
        f'<svg class="trend" viewBox="0 0 {width} {HEIGHT}" role="img" aria-label="{spoken}">'
        + "".join(parts)
        + "</svg>"
    )


def gap_bar(gap: float, reach: float) -> str:
    """The jury's average minus the crowd: to the left the crowd is higher, to the right the jury."""
    size = abs(gap) / reach * 50
    left = 50 - size if gap < 0 else 50
    return (
        f'<div class="gap-bar" aria-hidden="true">{_alert_lines(reach)}<span class="zero"></span>'
        f'<span class="bar" style="left:{left:.2f}%;width:{size:.2f}%"></span></div>'
    )


def gap_trend(track: Track, period: Period) -> str:
    """The same gap over the period, with the jury higher at the top.

    Each candidate has its own scale. The band between the alert lines shows how large it is.
    """
    width, height = 260, 44
    reach = max(THRESHOLD * 2, *(abs(forecast.diff) for _, forecast in track))
    span = _span(period)

    def x(date: Date) -> float:
        return 4 + (date - period[0]).days / span * (width - 8)

    def y(gap: float) -> float:
        return height / 2 - gap / reach * (height / 2 - 4)

    band = (
        f'<rect class="alert-band" x="0" y="{y(THRESHOLD):.1f}" width="{width}" '
        f'height="{y(-THRESHOLD) - y(THRESHOLD):.1f}"/>'
    )
    points = [(x(date), y(forecast.diff)) for date, forecast in track]
    path = " ".join(f"{across:.1f},{down:.1f}" for across, down in points)
    line = f'<polyline class="gap-line" points="{path}"/>' if len(points) > 1 else ""
    return (
        f'<svg class="gap-trend" viewBox="0 0 {width} {height}" aria-hidden="true">'
        f'{band}<line class="zero" x1="0" x2="{width}" y1="{y(0):.1f}" y2="{y(0):.1f}"/>{line}'
        f'<circle cx="{points[-1][0]:.1f}" cy="{points[-1][1]:.1f}" r="3.5"/></svg>'
    )


def whole(value: float) -> str:
    """A probability as a reader says it: 48%, or <1% for one that is small but not nothing."""
    return "<1%" if 0 < value < 0.01 else f"{value:.0%}"


def short(date: Date) -> str:
    return f"{date.day} {date:%b}"


def tracks(days: Sequence[Snapshot]) -> dict[str, Track]:
    """Return each candidate's forecasts by date. One tracked later simply starts later."""
    found: dict[str, Track] = {}
    for day in days:
        for forecast in day.forecasts:
            found.setdefault(forecast.candidate, []).append((day.date, forecast))
    return found


def _alert_lines(reach: float) -> str:
    return "".join(
        f'<span class="alert-line" style="left:{50 + gap / reach * 50:.2f}%"></span>'
        for gap in (-THRESHOLD, THRESHOLD)
    )


def _span(period: Period) -> int:
    return max((period[1] - period[0]).days, SHORTEST)


def _dates(period: Period, most: int) -> list[Date]:
    """The dates to name on the axis, at most `most` steps from the first to the last."""
    first, span = period[0], _span(period)
    step = next((step for step in STEPS if span / step <= most), STEPS[-1])
    return [first + timedelta(days=offset) for offset in range(0, span + 1, step)]


def _reading(date: Date, forecast: Forecast) -> str:
    return " · ".join(
        [short(date), *(f"{label} {whole(read(forecast))}" for label, read in FORECASTERS.values())]
    )


def _line(forecaster: str, points: Sequence[tuple[Date, float, float]]) -> str:
    """Join the recorded days. Where days are missing, a paler line only bridges them."""
    runs = [[points[0]]]
    for point in points[1:]:
        if (point[0] - runs[-1][-1][0]).days > 1:
            runs.append([])
        runs[-1].append(point)
    parts = [
        f'<line class="bridge {forecaster}" x1="{before[-1][1]:.1f}" y1="{before[-1][2]:.1f}" '
        f'x2="{after[0][1]:.1f}" y2="{after[0][2]:.1f}"/>'
        for before, after in pairwise(runs)
    ]
    for run in runs:
        if len(run) > 1:
            path = " ".join(f"{across:.1f},{down:.1f}" for _, across, down in run)
            parts.append(f'<polyline class="line {forecaster}" points="{path}"/>')
        elif run is not runs[-1]:  # the last day has its own mark
            _, across, down = run[0]
            parts.append(f'<circle class="{forecaster}" cx="{across:.1f}" cy="{down:.1f}" r="3"/>')
    return "".join(parts)


def _readouts(points: Sequence[tuple[float, Date, Forecast]], floor: float) -> str:
    """For each day, an area that shows its date and numbers above the chart while hovered."""
    places = [place for place, _, _ in points]
    middles = [(a + b) / 2 for a, b in pairwise(places)]
    starts, ends = [LEFT, *middles], [*middles, places[-1] + 8]
    return "".join(
        f'<g class="day"><rect x="{start:.1f}" y="0" width="{end - start:.1f}" height="{HEIGHT}"/>'
        f'<line x1="{place:.1f}" x2="{place:.1f}" y1="{TOP - 6}" y2="{floor:.1f}"/>'
        f'<text x="{LEFT}" y="13">{escape(_reading(date, forecast))}</text></g>'
        for start, end, (place, date, forecast) in zip(starts, ends, points)
    )


def _spread(wanted: dict[str, float]) -> dict[str, float]:
    """Move labels apart vertically until none covers another, keeping their order."""
    names = sorted(wanted, key=wanted.__getitem__)
    placed: list[float] = []
    for name in names:
        placed.append(max(wanted[name], placed[-1] + LABEL_GAP) if placed else wanted[name])
    lowest = HEIGHT - BOTTOM
    for index in reversed(range(len(placed))):
        placed[index] = min(placed[index], lowest)
        lowest = placed[index] - LABEL_GAP
    return dict(zip(names, placed))
