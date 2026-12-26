"""The alert rule. SPEC.md, "Divergence alert", explains it."""

from collections.abc import Iterable
from statistics import fmean
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

THRESHOLD = 0.03
# In binary floats 0.29 - 0.26 is slightly less than 0.03. This absorbs that rounding error,
# and is far too small to flag a real difference below the threshold.
ROUNDING_ERROR = 1e-9

Probability = Annotated[float, Field(ge=0, le=1)]


class Forecast(BaseModel):
    """One candidate's probability of winning, according to the crowd and to each juror."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate: str
    crowd_prob: Probability
    ai_claude: Probability
    ai_gemini: Probability
    ai_deepseek: Probability

    @property
    def ai_avg(self) -> float:
        return fmean((self.ai_claude, self.ai_gemini, self.ai_deepseek))

    @property
    def diff(self) -> float:
        """Positive when the jury rates the candidate higher than the crowd does."""
        return self.ai_avg - self.crowd_prob


def flag_divergences(forecasts: Iterable[Forecast]) -> list[Forecast]:
    """Return the forecasts where jury and crowd differ by the threshold or more."""
    lowest = THRESHOLD - ROUNDING_ERROR
    return [forecast for forecast in forecasts if abs(forecast.diff) >= lowest]
