"""Data classes for test results (design, section 3.6).

``Sample`` is one reading, as the sampler records it. ``TestRun`` is a whole
run: the same structure for every ammeter type (API-2). ``Comparison`` is a
comparison of several runs (BON-3).
"""
import dataclasses
import math
import platform
import secrets
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Dict, Optional, Sequence, Tuple

import pandas as pd

from src.analysis.reliability import INTERVAL_METHOD, Reliability, assess
from src.analysis.statistics import Analysis, analyse
from src.utils.config import AmmeterSpec, ReliabilitySettings, SamplingSettings

if TYPE_CHECKING:
    # Only for the type hint: the sampler imports this module, so importing it
    # here when the program runs would be circular.
    from src.testing.sampler import SamplingResult

# Version of the run.json format. Increase it whenever RUN_FORMAT changes;
# otherwise runs saved in the old format would be reported as damaged.
SCHEMA_VERSION = 1

# The file, next to run.json, that holds the run's readings.
SAMPLES_FILE = "readings.csv"

# Version of the comparison.json format, and the file next to it that holds
# the side-by-side table.
COMPARISON_SCHEMA_VERSION = 1
TABLE_FILE = "comparison.csv"

# What each entry of run.json holds, as written by TestRun.metadata(). The
# result store checks every file it reads against this, so a damaged one is
# reported at once instead of failing later in a report or a comparison.
TEXT = "text"
TIME = "a time in ISO 8601 form"
COUNT = "a whole number, 0 or more"
NUMBER = "a number"
FIGURE = "a number or null"           # null: undefined
MAPPING = "a mapping"                 # its keys differ from run to run
RUN_FORMAT = {
    "schema_version": COUNT,
    "run_id": TEXT,
    "status": TEXT,
    "ammeter": {"name": TEXT, "type": TEXT, "method": TEXT, "host": TEXT, "port": COUNT,
                "command": TEXT},
    "started_at": TIME,
    "finished_at": TIME,
    "sampling": {"count": COUNT, "duration_s": NUMBER, "frequency_hz": NUMBER,
                 "request_timeout_s": NUMBER},
    "environment": {"python": TEXT, "platform": TEXT},
    "statistics": {"n": COUNT, "mean": FIGURE, "median": FIGURE, "std_dev": FIGURE,
                   "min": FIGURE, "max": FIGURE},
    "consistency": {"robust_cv": FIGURE, "cv": FIGURE, "sem": FIGURE, "mad": FIGURE},
    "undefined_reasons": MAPPING,
    "timing": {"duration_s": FIGURE, "mean_lateness_s": FIGURE, "max_lateness_s": FIGURE,
               "achieved_frequency_hz": FIGURE},
    "errors": {"failed_samples": COUNT, "by_type": MAPPING},
    "samples_file": TEXT,
}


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


# Columns of the readings table, in order, and their pandas types. Text is kept
# as plain Python objects, with None for "no error", so that a table built from
# samples and one read back from CSV are equal with every pandas version.
READINGS_DTYPES = {
    "index": "int64",
    "scheduled_s": "float64",
    "actual_s": "float64",
    "timestamp": "object",
    "latency_s": "float64",
    "value_a": "float64",    # nan if the reading failed
    "error": "object",       # None if the reading succeeded
}


def readings_frame(samples: Sequence[Sample]) -> pd.DataFrame:
    """The samples as a table with one row each (``READINGS_DTYPES``)."""
    return pd.DataFrame({
        column: pd.Series([getattr(sample, column) for sample in samples], dtype=dtype)
        for column, dtype in READINGS_DTYPES.items()
    })


@dataclass(frozen=True)
class TestRun:
    """One run of one ammeter: its metadata (RES-2), samples and analysis."""
    # The name starts with "Test", so pytest would try to collect it as a test.
    __test__ = False

    run_id: Optional[str]         # None until the result store has saved the run
    status: str                   # completed, completed_with_errors or aborted
    ammeter: AmmeterSpec          # includes the resolved sampling settings
    request_timeout_s: float
    started_at: str               # UTC, ISO 8601
    finished_at: str              # UTC, ISO 8601
    duration_s: float
    mean_lateness_s: float
    max_lateness_s: float
    achieved_frequency_hz: float
    environment: Dict[str, str]
    samples: Tuple[Sample, ...]
    analysis: Analysis

    @classmethod
    def from_sampling(cls, ammeter: AmmeterSpec, request_timeout_s: float,
                      result: "SamplingResult") -> "TestRun":
        """Analyse what the sampler recorded and build the run, not yet saved."""
        return cls(
            run_id=None,
            status=result.status,
            ammeter=ammeter,
            request_timeout_s=request_timeout_s,
            started_at=result.started_at,
            finished_at=result.ended_at,
            duration_s=result.duration_s,
            mean_lateness_s=result.mean_lateness_s,
            max_lateness_s=result.max_lateness_s,
            achieved_frequency_hz=result.achieved_frequency_hz,
            environment=_environment(),
            samples=result.samples,
            # Only successful readings are analysed (design, section 3.7).
            analysis=analyse([s.value_a for s in result.samples if s.ok]),
        )

    def metadata(self) -> Dict[str, Any]:
        """The content of ``run.json``: everything except the readings."""
        sampling: SamplingSettings = self.ammeter.sampling
        # An error is stored as "ErrorType: message".
        failed = Counter(s.error.split(":", 1)[0] for s in self.samples if not s.ok)
        return {
            "schema_version": SCHEMA_VERSION,
            "run_id": self.run_id,
            "status": self.status,
            "ammeter": {
                "name": self.ammeter.name,
                "type": self.ammeter.type,
                "method": self.ammeter.method,
                "host": self.ammeter.host,
                "port": self.ammeter.port,
                "command": self.ammeter.command,
            },
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "sampling": {
                "count": sampling.count,
                "duration_s": sampling.duration_s,
                "frequency_hz": sampling.frequency_hz,
                "request_timeout_s": self.request_timeout_s,
            },
            "environment": dict(self.environment),
            "statistics": asdict(self.analysis.statistics),
            "consistency": asdict(self.analysis.consistency),
            "undefined_reasons": dict(self.analysis.undefined_reasons),
            "timing": {
                "duration_s": _finite_or_none(self.duration_s),
                "mean_lateness_s": _finite_or_none(self.mean_lateness_s),
                "max_lateness_s": _finite_or_none(self.max_lateness_s),
                "achieved_frequency_hz": _finite_or_none(self.achieved_frequency_hz),
            },
            "errors": {
                "failed_samples": sum(failed.values()),
                "by_type": dict(sorted(failed.items())),
            },
            "samples_file": SAMPLES_FILE,
        }

    def to_dict(self) -> Dict[str, Any]:
        """``metadata()`` plus the readings, as a ``DataFrame`` under ``readings``.

        This is also what the result store returns when it loads the run, so
        fresh and stored runs can be used in the same way.
        """
        return {**self.metadata(), "readings": readings_frame(self.samples)}


@dataclass(frozen=True, eq=False)   # eq=False: a DataFrame cannot be compared with ==
class Comparison:
    """Several runs side by side, ranked by precision (BON-3 to BON-5, RES-3)."""
    comparison_id: Optional[str]     # None until the result store has saved it
    created_at: str                  # UTC, ISO 8601
    settings: ReliabilitySettings    # with the seed that was really used
    reliability: Reliability
    table: pd.DataFrame              # one row per run, in the order given

    @classmethod
    def from_runs(cls, runs: Sequence[Dict[str, Any]],
                  settings: ReliabilitySettings) -> "Comparison":
        """Compare ``runs``, given as the dictionaries that ``run_test()`` returns."""
        if settings.seed is None:
            # Choose the seed here, not in numpy, so that it can be stored and
            # the comparison reproduced.
            settings = dataclasses.replace(settings, seed=secrets.randbits(32))
        reliability = assess(runs, settings.bootstrap_resamples, settings.confidence_level,
                             settings.seed)
        return cls(None, datetime.now(timezone.utc).isoformat(), settings, reliability,
                   _comparison_table(runs, reliability))

    def metadata(self) -> Dict[str, Any]:
        """The content of ``comparison.json``: everything except the table."""
        winner = self.reliability.winner
        return {
            "schema_version": COMPARISON_SCHEMA_VERSION,
            "comparison_id": self.comparison_id,
            "created_at": self.created_at,
            "run_ids": list(self.table["run_id"]),
            "bootstrap": {
                "method": INTERVAL_METHOD,
                "resamples": self.settings.bootstrap_resamples,
                "confidence_level": self.settings.confidence_level,
                "seed": self.settings.seed,
            },
            "outcome": self.reliability.outcome,
            "winner": None if winner is None else {
                "run_id": winner.run_id, "name": winner.name, "method": winner.method},
            "ranking": [
                {**asdict(run), "interval": None if run.interval is None else list(run.interval)}
                for run in self.reliability.ranking],
            "not_ranked": [asdict(run) for run in self.reliability.not_ranked],
            "table_file": TABLE_FILE,
        }

    def to_dict(self) -> Dict[str, Any]:
        """``metadata()`` plus the side-by-side table, as a ``DataFrame`` under ``table``."""
        return {**self.metadata(), "table": self.table}


def _comparison_table(runs: Sequence[Dict[str, Any]], reliability: Reliability) -> pd.DataFrame:
    """The side-by-side table (BON-3). An undefined figure is nan, and an empty cell in the CSV."""
    ranking = {run.run_id: run for run in reliability.ranking}
    statistics, consistency = RUN_FORMAT["statistics"], RUN_FORMAT["consistency"]
    rows = []
    for run in runs:
        ranked = ranking.get(run["run_id"])
        low, high = (ranked and ranked.interval) or (None, None)
        rows.append({
            "run_id": run["run_id"],
            **{key: run["ammeter"][key] for key in ("name", "type", "method")},
            "status": run["status"],
            "started_at": run["started_at"],
            **{key: run["sampling"][key] for key in ("count", "duration_s", "frequency_hz")},
            **{key: run["statistics"][key] for key in statistics},
            **{key: run["consistency"][key] for key in consistency},
            "robust_cv_low": low,
            "robust_cv_high": high,
            "rank": ranked and ranked.rank,
        })
    table = pd.DataFrame(rows)
    # Set the types explicitly: a column whose figures are all undefined would
    # otherwise hold None. "Int64", unlike "int64", allows a missing rank.
    figures = [*statistics, *consistency, "robust_cv_low", "robust_cv_high"]
    figures.remove("n")
    return table.astype({**dict.fromkeys(figures, "float64"), "rank": "Int64"})


def _finite_or_none(value: float) -> Optional[float]:
    """JSON has no nan, so an undefined timing figure is stored as null."""
    return value if math.isfinite(value) else None


def _environment() -> Dict[str, str]:
    # The computer's name is deliberately left out: results may be committed
    # to the public repository (design, section 3.6).
    return {"python": platform.python_version(), "platform": platform.platform()}
