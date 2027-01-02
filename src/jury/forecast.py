"""What the jury says about the candidates."""

from dataclasses import dataclass
from statistics import fmean

from pydantic import BaseModel, ConfigDict

from jury.answer import Probability
from jury.reply import Reply


class JuryForecast(BaseModel):
    """One candidate's probability of winning, according to each juror."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate: str
    ai_claude: Probability
    ai_deepseek: Probability

    @property
    def ai_avg(self) -> float:
        return fmean((self.ai_claude, self.ai_deepseek))


@dataclass(frozen=True)
class JuryReasons:
    """Why each juror gave one candidate its probability, in the juror's own words.

    A reason is empty if the juror gave none that can be used.
    """

    candidate: str
    claude: str
    deepseek: str


@dataclass(frozen=True)
class Verdict:
    """The jury's answer: one forecast and one pair of reasons per candidate, in the same order.

    `replies` holds each juror's whole answer and the model that gave it, by the juror's name.
    """

    forecasts: list[JuryForecast]
    reasons: list[JuryReasons]
    replies: dict[str, Reply]
