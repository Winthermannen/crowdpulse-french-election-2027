"""One candidate's chances according to the jury."""

from statistics import fmean

from pydantic import BaseModel, ConfigDict

from jury.answer import Probability


class JuryForecast(BaseModel):
    """One candidate's probability of winning, according to each juror."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    candidate: str
    ai_claude: Probability
    ai_gemini: Probability
    ai_deepseek: Probability

    @property
    def ai_avg(self) -> float:
        return fmean((self.ai_claude, self.ai_gemini, self.ai_deepseek))
