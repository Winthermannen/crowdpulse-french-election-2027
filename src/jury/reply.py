"""What a juror's provider sent back."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Reply:
    """A juror's answer as written, and which model gave it."""

    text: str
    model: str  # as the provider names it in its answer
    build: str = ""  # the provider's mark of the exact build, when it gives one
