"""Ranking runs by precision (BON-3 to BON-5; design, section 3.7).

``assess()`` follows section 9.1 of the specification: the run with the lowest
robust CV is the most reliable, but it is named as the winner only if its
bootstrap confidence interval lies clear of the next run's. Each ammeter uses
one measurement method, so ranking the ammeters also ranks the methods.
"""
import inspect
import math
import warnings
from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np
from scipy.stats import bootstrap

from src.analysis.statistics import robust_cv

# What the comparison concludes.
CLEAR_WINNER = "clear_winner"
NO_CLEAR_WINNER = "no_clear_winner"
NO_RANKING = "no_ranking"            # fewer than two runs can be ranked

# How the interval is taken from the resampled values. scipy's default, BCa,
# can fail when many resamples give the same value, which is common for a
# median-based figure of a short run.
INTERVAL_METHOD = "percentile"

# scipy 1.15 renamed the argument that takes the random generator.
_GENERATOR_ARGUMENT = ("rng" if "rng" in inspect.signature(bootstrap).parameters
                       else "random_state")

# Largest number of values resampled at once, which limits the memory a long
# run needs (8 bytes for each value, and a few copies).
_MAX_BATCH_VALUES = 1_000_000


@dataclass(frozen=True)
class RankedRun:
    """One run's place in the ranking."""
    rank: int                                  # 1 is the most reliable
    run_id: str
    name: str
    method: str
    robust_cv: float
    interval: Optional[Tuple[float, float]]    # low, high; None if it has no finite limits


@dataclass(frozen=True)
class UnrankedRun:
    """A run that cannot be ranked, because its robust CV is undefined."""
    run_id: str
    name: str
    method: str
    reason: str


@dataclass(frozen=True)
class Reliability:
    """The ranking, and what can be concluded from it."""
    outcome: str                        # CLEAR_WINNER, NO_CLEAR_WINNER or NO_RANKING
    ranking: Tuple[RankedRun, ...]      # most reliable first
    not_ranked: Tuple[UnrankedRun, ...]

    @property
    def winner(self) -> Optional[RankedRun]:
        """The most reliable run, or None if there is no clear winner."""
        return self.ranking[0] if self.outcome == CLEAR_WINNER else None


def assess(runs: Sequence[Dict[str, Any]], resamples: int, confidence_level: float,
           seed: int) -> Reliability:
    """Rank ``runs``, given as the dictionaries that ``run_test()`` returns."""
    ranked, not_ranked = [], []
    for run in runs:
        run_id, ammeter = run["run_id"], run["ammeter"]
        value = run["consistency"]["robust_cv"]
        if value is None:
            reason = run["undefined_reasons"].get("robust_cv") or "its robust CV is undefined"
            # str(), because the store does not check the reasons in a file.
            not_ranked.append(UnrankedRun(run_id, ammeter["name"], ammeter["method"], str(reason)))
        else:
            interval = robust_cv_interval(run["readings"]["value_a"].dropna().to_numpy(),
                                          resamples, confidence_level, seed)
            ranked.append((value, run_id, ammeter, interval))

    ranked.sort(key=lambda item: item[0])
    ranking = tuple(
        RankedRun(rank, run_id, ammeter["name"], ammeter["method"], value, interval)
        for rank, (value, run_id, ammeter, interval) in enumerate(ranked, start=1))
    return Reliability(_outcome(ranking), ranking, tuple(not_ranked))


def robust_cv_interval(readings: Sequence[float], resamples: int, confidence_level: float,
                       seed: int) -> Optional[Tuple[float, float]]:
    """Bootstrap confidence interval of the robust CV, as (low, high).

    The generator is created here, so a run's interval depends only on its
    own readings and the settings, not on the runs it is compared with.

    Returns None if an end of the interval is not a finite number. This
    happens when too many resamples have a median of zero.
    """
    values = np.asarray(readings, dtype=float)
    if values.size < 2:
        return None
    with warnings.catch_warnings():
        # A median of zero, or an overflow, is expected here and handled below.
        # scipy also warns about a standard error that is not used here.
        warnings.simplefilter("ignore", RuntimeWarning)
        interval = bootstrap(
            (values,), _resampled_robust_cv, n_resamples=resamples,
            batch=max(1, _MAX_BATCH_VALUES // values.size), vectorized=True, axis=-1,
            confidence_level=confidence_level, method=INTERVAL_METHOD,
            **{_GENERATOR_ARGUMENT: np.random.default_rng(seed)}).confidence_interval
    low, high = float(interval.low), float(interval.high)
    return (low, high) if math.isfinite(low) and math.isfinite(high) else None


def _resampled_robust_cv(resampled: np.ndarray, axis: int = -1) -> np.ndarray:
    """The robust CV of each resample, with an undefined one as infinity.

    An infinite value counts as less precise than any other, so a few of them
    do not matter. A single nan would make the whole interval nan.
    """
    figures = robust_cv(resampled, axis=axis)
    return np.where(np.isfinite(figures), figures, np.inf)


def _outcome(ranking: Sequence[RankedRun]) -> str:
    """Whether the first run is clearly more precise than the second."""
    if len(ranking) < 2:
        return NO_RANKING
    first, second = ranking[0].interval, ranking[1].interval
    # Without an interval, nothing shows that the two really differ.
    if first is not None and second is not None and first[1] < second[0]:
        return CLEAR_WINNER
    return NO_CLEAR_WINNER
