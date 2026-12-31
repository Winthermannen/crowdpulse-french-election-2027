"""The latest poll and the election's basic facts. SPEC.md, "Evidence source", explains them."""

import logging
from collections.abc import Callable
from datetime import datetime

from fetchers.evidence import Evidence, EvidenceError
from fetchers.http import get_bytes
from fetchers.repere import read_repere
from fetchers.wikipedia_polls import read_wikipedia

logger = logging.getLogger(__name__)


def fetch_evidence(now: datetime, get: Callable[[str], bytes] = get_bytes) -> Evidence:
    """Return the latest poll with the facts around it, for the jurors.

    The Repère 2027 dataset comes first. Only if it cannot be read is French Wikipedia's page of
    polls, which gives the poll alone. `EvidenceError` means that neither gave a usable poll.
    """
    try:
        return read_repere(now, get)
    except EvidenceError as dataset_error:
        logger.warning("%s, so French Wikipedia's list of polls is read instead", dataset_error)
        try:
            return read_wikipedia(now, get)
        except EvidenceError as wikipedia_error:
            raise EvidenceError(
                f"no poll: {dataset_error}; and French Wikipedia's list: {wikipedia_error}"
            ) from wikipedia_error
