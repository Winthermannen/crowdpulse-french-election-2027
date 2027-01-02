"""What a juror may read besides the candidates' names. SPEC.md, "Anti-anchoring rule"."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from fetchers.attention import Attention
from fetchers.evidence import Evidence
from fetchers.news import Headline


@dataclass(frozen=True)
class Briefing:
    """The day's date, the news, the polls and facts, and who is being looked up.

    No field can hold market odds.
    """

    today: date
    headlines: Sequence[Headline]
    evidence: Evidence
    attention: Attention
