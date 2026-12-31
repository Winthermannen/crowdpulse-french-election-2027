"""Asks every juror and combines their answers. SPEC.md, "AI jury", explains the rules."""

import logging
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor

from fetchers.news import Headline
from jury.answer import CandidateForecast, InvalidAnswer, answer_schema, parse_answer
from jury.errors import JurorError
from jury.forecast import JuryForecast, JuryReasons, Verdict
from jury.jurors import JURORS, Juror
from jury.prompt import build_prompt

RETRY_DELAYS = (5, 30)  # seconds before the second and the third attempt, which is the last

logger = logging.getLogger(__name__)


class JuryError(Exception):
    """At least one juror gave no valid answer, so there is no jury forecast."""


def run_jury(
    candidates: Sequence[str],
    headlines: Sequence[Headline],
    sleep: Callable[[float], None] = time.sleep,
) -> Verdict:
    """Ask every juror separately and return their forecasts and reasons, in the given order.

    Each forecast needs only `crowd_prob` added to be ready for `record_snapshot`. If any juror
    fails, this raises `JuryError`: an average of the others would look like the jury's but
    would not be.
    """
    prompt = build_prompt(candidates, headlines)
    with ThreadPoolExecutor(len(JURORS)) as pool:
        asked = {
            juror.name: pool.submit(_ask, juror, prompt, candidates, sleep) for juror in JURORS
        }
    answers, failures = {}, []
    for name, future in asked.items():
        try:
            answers[name] = future.result()
        except (JurorError, InvalidAnswer) as error:
            failures.append(f"{name}: {error}")
    if failures:
        raise JuryError(f"no jury forecast, because of {'; '.join(failures)}")
    return Verdict(
        forecasts=[
            JuryForecast(
                candidate=candidate,
                **{f"ai_{name}": given[candidate].probability for name, given in answers.items()},
            )
            for candidate in candidates
        ],
        reasons=[
            JuryReasons(
                candidate, **{name: given[candidate].reason for name, given in answers.items()}
            )
            for candidate in candidates
        ],
    )


def _ask(
    juror: Juror, prompt: str, candidates: Sequence[str], sleep: Callable[[float], None]
) -> dict[str, CandidateForecast]:
    """Return the juror's first valid answer.

    Every attempt sends the same prompt in a new conversation. The juror is never told what was
    wrong with an earlier answer, because that would steer its forecast.
    """
    delays = iter(RETRY_DELAYS)
    while True:
        try:
            return parse_answer(juror.ask(prompt, answer_schema(candidates)), candidates)
        except (JurorError, InvalidAnswer) as error:
            delay = next(delays, None)
            if delay is None or not error.temporary:
                raise
            logger.warning("asking %s again in %s seconds: %s", juror.name, delay, error)
            sleep(delay)
