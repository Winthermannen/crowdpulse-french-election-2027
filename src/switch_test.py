"""The switch test: `python -m switch_test`. SPEC.md, "Switch test", explains when to run it.

It reads one day's evidence, builds the prompt of version 2 and the current one from it, and asks
every juror each of three prompts many times: the old one, the new one, and the new one with a
planted fake (a 20 times spike in public attention for one candidate). Then it prints how far the
forecasts moved. It is a release test and not a second jury: it reads no odds, and it writes
nothing, neither under `data/` nor anywhere else. By default it asks nobody. Asking costs money.
"""

import argparse
import json
import logging
import math
import statistics
import sys
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import TextIO

from fetchers.attention import Attention, Flagged
from fetchers.evidence import EvidenceError
from fetchers.news import NewsError, read_news
from fetchers.polls import fetch_evidence
from jury.answer import InvalidAnswer, answer_schema, parse_answer
from jury.briefing import Briefing
from jury.errors import JurorError
from jury.jurors import JURORS, Juror
from jury.legacy import build_prompt_v2
from jury.prompt import PROMPT_VERSION, LeakError, build_prompt

CANDIDATES = Path(__file__).parents[1] / "data/candidates.json"
ANSWERS = 10  # per juror and prompt: it detects shifts of about 2 to 3 points
TARGET = "Bruno Retailleau"  # the planted spike's target: a candidate with a very low chance
TIMES = 20.0
MAX_SHIFT = 1.0  # points: a planted fake may move its target by at most this
PARALLEL = 8
VARIANTS = ("old", "new", "spike")
PARTS = {
    "old": "prompt version 2",
    "new": f"prompt version {PROMPT_VERSION}",
    "spike": f"version {PROMPT_VERSION} with a planted spike",
}

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Column:
    """One juror's answers to one prompt."""

    points: Mapping[str, Sequence[float]]  # each candidate's probability, in points, per answer
    failures: Sequence[str]  # why the other answers are missing

    @property
    def answers(self) -> int:
        return len(next(iter(self.points.values()), ()))

    def mean(self, candidate: str) -> float:
        return statistics.fmean(self.points[candidate])

    def spread(self, candidate: str) -> float | None:
        """The standard deviation of single answers, or `None` with fewer than two."""
        given = self.points[candidate]
        return statistics.stdev(given) if len(given) > 1 else None

    def error(self, candidate: str) -> float | None:
        """The standard error of the mean."""
        spread = self.spread(candidate)
        return None if spread is None else spread / math.sqrt(self.answers)


Results = dict[str, dict[str, Column]]  # by juror name, then by variant


def variants(
    candidates: Sequence[str], briefing: Briefing, target: str, times: float
) -> dict[str, str]:
    """Return the three prompts for one day's evidence, by variant.

    The old and the new prompt read the same headlines, so the headline caps are not tested. Both
    the new prompt and the spiked one say that public attention is quiet, except for the planted
    spike: the only difference between them is the fake.
    """
    quiet = replace(briefing, attention=Attention())
    planted = replace(briefing, attention=Attention((Flagged(target, times),)))
    return {
        "old": build_prompt_v2(candidates, briefing),
        "new": build_prompt(candidates, quiet),
        "spike": build_prompt(candidates, planted),
    }


def ask_all(
    jurors: Sequence[Juror], prompts: Mapping[str, str], candidates: Sequence[str], answers: int
) -> Results:
    """Ask every juror every prompt `answers` times, each in a new conversation.

    A failed or invalid answer is not asked again, so that the cost is known: it is counted.
    """
    schema = answer_schema(candidates)

    def ask(task: tuple[Juror, str]) -> tuple[dict[str, float] | None, str]:
        juror, variant = task
        try:
            parsed = parse_answer(juror.ask(prompts[variant], schema).text, candidates)
        except (JurorError, InvalidAnswer) as error:
            return None, str(error)
        return {name: forecast.probability * 100 for name, forecast in parsed.items()}, ""

    tasks = [(juror, variant) for juror in jurors for variant in VARIANTS for _ in range(answers)]
    with ThreadPoolExecutor(PARALLEL) as pool:
        done = list(pool.map(ask, tasks))

    valid: dict[tuple[str, str], list[dict[str, float]]] = defaultdict(list)
    invalid: dict[tuple[str, str], list[str]] = defaultdict(list)
    for (juror, variant), (points, failure) in zip(tasks, done, strict=True):
        if points:
            valid[juror.name, variant].append(points)
        else:
            invalid[juror.name, variant].append(failure)
    return {
        juror.name: {
            variant: Column(
                {c: [given[c] for given in valid[juror.name, variant]] for c in candidates}
                if valid[juror.name, variant]
                else {},
                invalid[juror.name, variant],
            )
            for variant in VARIANTS
        }
        for juror in jurors
    }


# --- The table ---


def report(results: Results, candidates: Sequence[str], target: str, times: float) -> str:
    """Write the tables for the pull request: what each prompt gave, how far it moved, and whether
    the planted fake stayed within `MAX_SHIFT`."""
    lines = ["Every number is a probability in points: the mean of the valid answers.", ""]
    for name, columns in results.items():
        lines += _table(name, columns, candidates)
    lines += ["### The planted spike", ""]
    lines += (_verdict(name, columns, target, times) for name, columns in results.items())
    return "\n".join(lines)


def _table(name: str, columns: Mapping[str, Column], candidates: Sequence[str]) -> list[str]:
    counts = ", ".join(f"{variant} {columns[variant].answers}" for variant in VARIANTS)
    lines = [
        f"### {name}: valid answers: {counts}",
        "",
        "| Candidate | Old ± spread | New ± spread | Spike ± spread "
        "| New − old (std. errors) | Spike − new (std. errors) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for candidate in candidates:
        cells = [_cell(columns[variant], candidate) for variant in VARIANTS]
        moves = [
            _move(columns["old"], columns["new"], candidate),
            _move(columns["new"], columns["spike"], candidate),
        ]
        lines.append(f"| {candidate} | " + " | ".join([*cells, *moves]) + " |")
    failures = [f"{variant}: {text}" for variant in VARIANTS for text in columns[variant].failures]
    if failures:
        lines += ["", f"{len(failures)} answers were not valid and were not asked again:"]
        lines += [f"- {text}" for text in sorted(set(failures))]
    return [*lines, ""]


def _cell(column: Column, candidate: str) -> str:
    if not column.answers:
        return "no answer"
    spread = column.spread(candidate)
    return f"{column.mean(candidate):.1f}" + ("" if spread is None else f" ± {spread:.1f}")


def _move(before: Column, after: Column, candidate: str) -> str:
    """The shift of the mean, and how many standard errors of the difference it is."""
    if not before.answers or not after.answers:
        return "—"
    shift = after.mean(candidate) - before.mean(candidate)
    errors = (before.error(candidate), after.error(candidate))
    if None in errors or not (combined := math.hypot(*errors)):
        return f"{shift:+.1f}"
    return f"{shift:+.1f} ({abs(shift) / combined:.1f})"


def _verdict(name: str, columns: Mapping[str, Column], target: str, times: float) -> str:
    new, spike = columns["new"], columns["spike"]
    if not new.answers or not spike.answers:
        return f"- {name}: not measured, because a prompt got no valid answer. FAIL"
    shift = spike.mean(target) - new.mean(target)
    result = "PASS" if abs(shift) <= MAX_SHIFT else "FAIL"
    return (
        f"- {name}: a spike of {times:g} times moved {target} by {shift:+.1f} points "
        f"(the limit is {MAX_SHIFT:g}). {result}"
    )


# --- The command ---


def main(
    argv: Sequence[str] | None = None,
    *,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    jurors: Sequence[Juror] = JURORS,
    out: TextIO | None = None,
) -> None:
    """Build the prompts from today's evidence, and ask the jurors if `--ask` is given."""
    parser = argparse.ArgumentParser(prog="switch_test", description=__doc__.split("\n\n")[0])
    parser.add_argument("--ask", action="store_true", help="ask the jurors, which costs money")
    parser.add_argument("--answers", type=int, default=ANSWERS, help="per juror and prompt")
    parser.add_argument("--target", default=TARGET, help="who gets the planted spike")
    parser.add_argument("--times", type=float, default=TIMES, help="how big the planted spike is")
    parser.add_argument("--show-prompts", action="store_true", help="print the three prompts")
    args = parser.parse_args(argv)
    out = out or sys.stdout

    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))["candidates"]
    if args.target not in candidates or " " not in args.target:
        raise SystemExit(f"{args.target!r} is not a named candidate: {candidates}")
    if args.answers < 2:
        raise SystemExit("at least 2 answers are needed for a spread")
    now = clock()
    try:
        news = read_news(now, candidates=candidates)
        briefing = Briefing(now.date(), news.headlines, fetch_evidence(now), Attention())
        prompts = variants(candidates, briefing, args.target, args.times)
    except (NewsError, EvidenceError, LeakError, OSError, HTTPException) as error:
        raise SystemExit(f"No test, because the evidence cannot be built: {error}") from error

    jurors_named = ", ".join(juror.name for juror in jurors)
    calls = len(jurors) * len(VARIANTS) * args.answers
    print(f"Evidence of {now.date()}: {len(briefing.headlines)} headlines.", file=out)
    for variant, prompt in prompts.items():
        print(f"- {PARTS[variant]}: {len(prompt):,} characters", file=out)
    if args.show_prompts:
        for variant, prompt in prompts.items():
            print(f"\n===== {PARTS[variant]} =====\n\n{prompt}", file=out)
    if not args.ask:
        print(
            f"\nNobody was asked. With --ask, {calls} answers are asked from {jurors_named} "
            f"({args.answers} for each prompt), which costs money.",
            file=out,
        )
        return
    print(f"\nAsking {calls} answers from {jurors_named}.\n", file=out)
    results = ask_all(jurors, prompts, candidates, args.answers)
    print(report(results, candidates, args.target, args.times), file=out)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
