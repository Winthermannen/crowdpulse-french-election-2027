"""What every juror raises when it gives no answer."""

# Other statuses in the 400s mean that the same request would fail again.
TEMPORARY_STATUSES = {408, 409, 429}


class JurorError(Exception):
    """The juror gave no answer. `temporary` says whether asking again could help."""

    def __init__(self, message: str, temporary: bool = True):
        super().__init__(message)
        self.temporary = temporary


def refused(status: int, explanation: str) -> JurorError:
    """The error for a provider that answered with an HTTP status in place of an answer."""
    return JurorError(
        f"answered {status}: {explanation}",
        temporary=status >= 500 or status in TEMPORARY_STATUSES,
    )
