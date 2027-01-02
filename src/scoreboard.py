"""Rewrites the README's scoreboard from the ledger: `python -m scoreboard`.

SPEC.md, "Scoreboard", explains what it shows before the election has a result.
"""

import datetime
from pathlib import Path
from statistics import fmean

from mcp_server.day_record import RecordError, read_records, records_beside, series_start
from mcp_server.divergence import THRESHOLD, flag_divergences
from mcp_server.ledger import LEDGER, LedgerError, Snapshot, read_snapshots

README = Path(__file__).parents[1] / "README.md"
START, END = "<!-- scoreboard:start -->", "<!-- scoreboard:end -->"
HISTORY_DAYS = 14

UNSCORED = """\
There is no Brier Score before the election: it needs the result, so scoring happens afterwards. \
Until then a gap shows only that the jury and the crowd disagree, not who is right."""


def main(readme: Path = README, ledger: Path = LEDGER) -> None:
    """Replace what is between the two markers in the README. The rest stays as it is."""
    try:
        days = read_snapshots(ledger)
        series_from = series_start(read_records(records_beside(ledger)))
    except (LedgerError, RecordError) as error:
        raise SystemExit(f"The scoreboard is not updated: {error}") from error
    text = readme.read_bytes().decode("utf-8")
    before, start, rest = text.partition(START)
    _, end, after = rest.partition(END)
    if not (start and end) or START in after or END in before + after:
        raise SystemExit(f"{readme.name} must hold {START} and then {END}, once each")
    section = "\n\n".join([start, _render(days, series_from), end])
    readme.write_bytes((before + section + after).encode("utf-8"))


def _render(days: list[Snapshot], series_from: datetime.date | None) -> str:
    if not days:
        return f"No day is recorded yet.\n\n{UNSCORED}"
    series = [day for day in days if series_from is not None and day.date >= series_from]
    pilot = [day for day in days if day not in series]
    if series:
        days = series  # the pilot is kept in the ledger, but is not part of the figures below
    latest = days[-1]
    flagged = ", ".join(
        f"{forecast.candidate} ({points(forecast.diff)})"
        for forecast in flag_divergences(latest.forecasts)
    )
    forecasts = "\n".join(
        f"| {f.candidate} | {f.crowd_prob:.2%} | {f.ai_avg:.2%} | {points(f.diff)} "
        f"| {f.ai_claude:.2%} | {f.ai_deepseek:.2%} |"
        for f in sorted(latest.forecasts, key=lambda f: f.crowd_prob, reverse=True)
    )
    history = "\n".join(
        f"| {day.date} | {mean_gap(day):.2f} | {len(flag_divergences(day.forecasts))} |"
        for day in days[: -HISTORY_DAYS - 1 : -1]
    )
    return f"""\
{_recorded(days, pilot, series_from)} {UNSCORED}

### Chance of winning, {latest.date}

The gap is the AI jury's average minus the crowd, in percentage points.

| Candidate | Crowd | AI jury | Gap | Claude | DeepSeek |
| --- | ---: | ---: | ---: | ---: | ---: |
{forecasts}

Diverging by {THRESHOLD * 100:g} points or more: {flagged or "nobody"}.

### Gap over time

The mean gap is the average over all candidates, ignoring the sign. It is \
{fmean(map(mean_gap, days)):.2f} points over all {"series" if series_from else "recorded"} days. \
The table shows the latest {HISTORY_DAYS} at most.

| Date | Mean gap | Candidates diverging |
| --- | ---: | ---: |
{history}"""


def _recorded(
    days: list[Snapshot], pilot: list[Snapshot], series_from: datetime.date | None
) -> str:
    """Say how many days are recorded, and which of them belong to the series."""
    counted = (
        f"1 day recorded, on {days[-1].date}."
        if len(days) == 1
        else f"{len(days)} days recorded, from {days[0].date} to {days[-1].date}."
    )
    if series_from is None:
        return (
            f"The series has not started. {counted} It is a pilot, when the jurors read only the "
            "news. The series starts with the next daily run, which also gives them the latest "
            "poll and the basic facts of the election."
        )
    earlier = ""
    if pilot:
        count = f"{len(pilot)} earlier pilot day{'' if len(pilot) == 1 else 's'}"
        earlier = f" {count}, with only the news, {'is' if len(pilot) == 1 else 'are'} not counted."
    return (
        f"The series started on {series_from}, the first day on which the jurors also read the "
        f"latest poll and the basic facts of the election. In the series, {counted[0].lower()}"
        f"{counted[1:]}{earlier}"
    )


def mean_gap(day: Snapshot) -> float:
    return fmean(abs(forecast.diff) * 100 for forecast in day.forecasts)


def points(diff: float) -> str:
    return f"{diff * 100:+z.2f}"  # z: a tiny negative rounds to +0.00, not to -0.00


if __name__ == "__main__":
    main()
