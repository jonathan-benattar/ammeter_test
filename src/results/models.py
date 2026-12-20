"""Data classes for test results (design, section 3.6).

``Sample`` is one reading, as the sampler records it. The run as a whole
(``TestRun``) and the comparison of runs are added in later milestones.
"""
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Sample:
    """One reading and its timing (SAMP-4; design, section 3.4).

    Times ending in ``_s`` are seconds, measured from the start of the run
    with a monotonic clock, so they are not affected by changes to the
    system's wall clock.
    """
    index: int                 # 0, 1, 2, ...
    scheduled_s: float         # due time
    actual_s: float            # time the request was sent
    timestamp: str             # wall-clock time of the request, UTC, ISO 8601
    latency_s: float           # time from request to reply (or to the error)
    value_a: Optional[float]   # the reading in amperes; None if it failed
    error: Optional[str]       # "ErrorType: message" if it failed; None otherwise

    @property
    def lateness_s(self) -> float:
        """How long after its due time the request was sent."""
        return self.actual_s - self.scheduled_s

    @property
    def ok(self) -> bool:
        """True if a reading was received."""
        return self.error is None
