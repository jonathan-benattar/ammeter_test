"""Timed sampling of one ammeter (SAMP-1 to SAMP-4; design, section 3.4).

D2, absolute schedule: sample ``i`` is due at ``start + i / frequency``. Each
due time is computed from the start, not from the previous sample, so a late
sample does not delay the ones after it and timing error does not build up.
If a reading takes longer than the interval, the next one starts at once and
is recorded as late; samples are never skipped, so the count is always met.

D9, failures: a failed reading is recorded and sampling continues, but
``max_consecutive_failures`` failures in a row stop the run as ``aborted``.

The clock and sleep functions are arguments, so tests can run the schedule
instantly on a fake clock and check it exactly.
"""
import math
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Callable, List, Tuple

from src.errors import AmmeterError
from src.results.models import Sample
from src.testing.ammeter import Ammeter
from src.utils.config import SamplingSettings

# Run status values.
COMPLETED = "completed"                          # every reading succeeded
COMPLETED_WITH_ERRORS = "completed_with_errors"  # all samples taken, some failed
ABORTED = "aborted"                              # stopped by failures in a row


@dataclass(frozen=True)
class SamplingResult:
    """The samples of one run and how the run went."""
    samples: Tuple[Sample, ...]
    status: str            # COMPLETED, COMPLETED_WITH_ERRORS or ABORTED
    started_at: str        # wall-clock start, UTC, ISO 8601
    ended_at: str          # wall-clock end, UTC, ISO 8601
    duration_s: float      # from the start to the end of the run

    @property
    def failed_count(self) -> int:
        """Number of failed readings."""
        return sum(1 for s in self.samples if not s.ok)

    @property
    def mean_lateness_s(self) -> float:
        """Mean time by which requests were sent after their due times; nan with no samples."""
        if not self.samples:
            return math.nan
        return sum(s.lateness_s for s in self.samples) / len(self.samples)

    @property
    def max_lateness_s(self) -> float:
        """Largest time by which a request was sent after its due time; nan with no samples."""
        return max((s.lateness_s for s in self.samples), default=math.nan)

    @property
    def achieved_frequency_hz(self) -> float:
        """Samples taken per second over the whole run; nan if the run took no time."""
        if self.duration_s <= 0:
            return math.nan
        return len(self.samples) / self.duration_s


def take_samples(ammeter: Ammeter, sampling: SamplingSettings, max_consecutive_failures: int,
                 # The clocks and sleep are arguments, not called directly, so
                 # that tests can pass a fake clock that moves only when told
                 # to. The tests then check the schedule exactly, and run
                 # instantly instead of waiting in real time. Normal callers
                 # leave these out and get the real functions below.
                 clock: Callable[[], float] = time.perf_counter,      # monotonic, for timing
                 sleep: Callable[[float], None] = time.sleep,
                 wall_clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),  # UTC, for timestamps
                 ) -> SamplingResult:
    """Take ``sampling.count`` readings from ``ammeter`` at ``sampling.frequency_hz``.

    ``clock`` is a monotonic clock in seconds and ``sleep`` waits a number of
    seconds; ``wall_clock`` is read once, at the start. Each sample's UTC
    timestamp is the start time plus its offset on ``clock``, so timestamps
    stay consistent with the timing figures even if the system clock is
    adjusted during the run.

    After the last sample, waits until the full duration has passed, so the
    last sample also gets its interval and the run lasts the configured
    duration (SAMP-2). An aborted run ends at once.

    Only ``AmmeterError`` counts as a failed reading; any other exception is
    a bug and is raised.
    """
    start = clock()
    started_at = wall_clock()
    samples: List[Sample] = []
    failures_in_a_row = 0
    status = COMPLETED

    for index in range(sampling.count):
        scheduled = index / sampling.frequency_hz
        _sleep_until(start + scheduled, clock, sleep)
        sent = clock()
        try:
            value, error = ammeter.read(), None
        except AmmeterError as err:
            value, error = None, f"{type(err).__name__}: {err}"
        received = clock()
        samples.append(Sample(
            index=index,
            scheduled_s=scheduled,
            actual_s=sent - start,
            timestamp=(started_at + timedelta(seconds=sent - start)).isoformat(),
            latency_s=received - sent,
            value_a=value,
            error=error,
        ))
        if error is None:
            failures_in_a_row = 0
            continue
        status = COMPLETED_WITH_ERRORS
        failures_in_a_row += 1
        if failures_in_a_row >= max_consecutive_failures:
            status = ABORTED
            break

    if status != ABORTED:
        _sleep_until(start + sampling.duration_s, clock, sleep)
    duration = clock() - start
    return SamplingResult(
        samples=tuple(samples),
        status=status,
        started_at=started_at.isoformat(),
        ended_at=(started_at + timedelta(seconds=duration)).isoformat(),
        duration_s=duration,
    )


def _sleep_until(target: float, clock: Callable[[], float],
                 sleep: Callable[[float], None]) -> None:
    """Sleep until ``clock()`` reaches ``target``; return at once if it already has."""
    # A loop, in case a sleep ends slightly early.
    while (remaining := target - clock()) > 0:
        sleep(remaining)
