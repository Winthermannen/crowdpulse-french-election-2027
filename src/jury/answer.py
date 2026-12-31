"""What a juror must answer. SPEC.md, "AI jury", explains the rules."""

import json
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Annotated

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    ValidatorFunctionWrapHandler,
    WrapValidator,
    model_validator,
)

MAX_TOTAL_ERROR = 0.001  # room for probabilities rounded to four decimals
# In binary floats 1 - 0.999 is slightly more than 0.001. This absorbs that rounding error.
ROUNDING_ERROR = 1e-9

Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]


def _usable_or_empty(value: object, check: ValidatorFunctionWrapHandler) -> str:
    """Drop a reason that breaks the rules, because it must not cost the forecast it explains."""
    try:
        return check(value)
    except ValidationError:
        return ""


# The prompt asks for 40 words. The limit only stops a text that is no short reason at all.
Reason = Annotated[str, Field(max_length=600, pattern=r"\S"), WrapValidator(_usable_or_empty)]


def sum_to_one(probabilities: Iterable[float]) -> bool:
    """Apply the ledger's rule for a column of probabilities, which jurors must meet too."""
    return abs(sum(probabilities) - 1) <= MAX_TOTAL_ERROR + ROUNDING_ERROR


class InvalidAnswer(Exception):
    """The juror answered, but not with a probability for every candidate."""

    temporary = True  # a new attempt can give a valid answer


class CandidateForecast(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    candidate: str
    probability: Probability
    reason: Reason = ""  # empty when the juror gave none that can be used


class Answer(BaseModel):
    """One juror's answer. Validate it with the tracked candidates as `context`."""

    model_config = ConfigDict(strict=True, extra="forbid")

    forecasts: list[CandidateForecast]

    @model_validator(mode="after")
    def _cover_the_candidates(self, info: ValidationInfo) -> "Answer":
        given = Counter(forecast.candidate for forecast in self.forecasts)
        tracked = Counter(info.context)
        if given != tracked:
            missing, surplus = list(tracked - given), list(given - tracked)
            raise ValueError(f"missing {missing}, unknown or repeated {surplus}")
        probabilities = [forecast.probability for forecast in self.forecasts]
        if not sum_to_one(probabilities):
            raise ValueError(f"probabilities sum to {sum(probabilities):.4f}, not 1")
        return self


def parse_answer(text: str, candidates: Sequence[str]) -> dict[str, CandidateForecast]:
    """Return each candidate's probability and reason exactly as the juror gave them.

    Anything else is an `InvalidAnswer`. No probability is rescaled, filled in or dropped: a
    repaired answer would be recorded as a forecast that the juror never made. Only a reason that
    cannot be used is left out, as an empty text.
    """
    try:
        fields = json.loads(text, object_pairs_hook=_without_repeats)
        answer = Answer.model_validate(fields, context=candidates)
    except ValidationError as error:
        problems = [f"{'.'.join(map(str, e['loc']))} {e['msg']}".strip() for e in error.errors()]
        raise InvalidAnswer("; ".join(problems)) from error
    except (ValueError, RecursionError) as error:
        raise InvalidAnswer(f"Invalid JSON: {error}") from error
    return {forecast.candidate: forecast for forecast in answer.forecasts}


def _without_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Build a JSON object, refusing a repeated field: Python would keep the last value."""
    for name, count in Counter(name for name, _ in pairs).items():
        if count > 1:
            raise ValueError(f"repeated field {name!r}")
    return dict(pairs)


def answer_schema(candidates: Sequence[str]) -> dict[str, object]:
    """Return the JSON Schema for the providers that can enforce one.

    It uses only keywords that both Claude and DeepSeek accept, so the limits on numbers, on
    reasons, on repeated names and on the total are left to `parse_answer`.
    """
    forecast = {
        "type": "object",
        "properties": {
            "candidate": {"type": "string", "enum": list(candidates)},
            "probability": {"type": "number"},
            "reason": {"type": "string"},
        },
        "required": ["candidate", "probability", "reason"],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"forecasts": {"type": "array", "items": forecast}},
        "required": ["forecasts"],
        "additionalProperties": False,
    }
