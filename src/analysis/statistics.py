"""Statistics of one run's readings (ANL-1, BON-2, BON-6; design, section 3.7).

``analyse()`` is a pure function: readings in, figures out. A figure that is
undefined, such as the standard deviation of one value, is ``None`` instead of
nan or an error, and ``Analysis.undefined_reasons`` says why.

The consistency figures follow section 9.1 of the specification. The robust
CV ranks the ammeters, because a few very large readings (which Greenlee
produces) can dominate the standard deviation, and so the ordinary CV.
"""
import math
from dataclasses import dataclass, field
from typing import Dict, Optional, Sequence

import numpy as np
from scipy.stats import median_abs_deviation

NO_READINGS = "there are no successful readings"
ONE_READING = "at least two successful readings are needed"
ZERO_MEDIAN = "the median is zero"
ZERO_MEAN = "the mean is zero"
TOO_LARGE = "the readings are too large to calculate it"


@dataclass(frozen=True)
class Statistics:
    """The ANL-1 figures, in amperes. ``None`` means undefined."""
    n: int                      # number of successful readings
    mean: Optional[float]
    median: Optional[float]
    std_dev: Optional[float]    # sample standard deviation (n - 1)
    min: Optional[float]
    max: Optional[float]


@dataclass(frozen=True)
class Consistency:
    """The precision figures (specification, section 9.1). ``None`` means undefined."""
    robust_cv: Optional[float]  # 1.4826 x MAD / |median|; ranks the ammeters
    cv: Optional[float]         # std_dev / |mean|
    sem: Optional[float]        # standard uncertainty of the mean, std_dev / sqrt(n), in amperes
    mad: Optional[float]        # median absolute deviation from the median, unscaled, in amperes


@dataclass(frozen=True)
class Analysis:
    """All figures of one run, and why any of them is undefined."""
    statistics: Statistics
    consistency: Consistency
    undefined_reasons: Dict[str, str] = field(default_factory=dict)   # figure name -> reason


def robust_cv(values: np.ndarray, axis: int = -1) -> np.ndarray:
    """1.4826 x MAD / |median| along ``axis``; inf or nan where the median is zero."""
    # scale="normal" multiplies the MAD by 1.482602..., which the
    # specification rounds to 1.4826.
    return (median_abs_deviation(values, axis=axis, scale="normal")
            / np.abs(np.median(values, axis=axis)))


def analyse(readings: Sequence[float]) -> Analysis:
    """Calculate every figure for ``readings``, the successful readings of a run."""
    values = np.asarray(readings, dtype=float)
    n = int(values.size)
    figures: Dict[str, Optional[float]] = dict.fromkeys(
        ("mean", "median", "std_dev", "min", "max", "robust_cv", "cv", "sem", "mad"))
    undefined_reasons: Dict[str, str] = {}

    # Readings near the largest possible float overflow to inf or nan. That is
    # handled below, so numpy does not need to warn about it.
    with np.errstate(all="ignore"):
        if n >= 1:
            figures.update(mean=np.mean(values), median=np.median(values),
                           min=np.min(values), max=np.max(values))
        if n >= 2:
            std_dev = np.std(values, ddof=1)
            figures.update(std_dev=std_dev, sem=std_dev / math.sqrt(n),
                           mad=median_abs_deviation(values))
            # Divide by the absolute value of the median and mean (Q14): a
            # reversed (negative) current must not give a negative CV, which
            # would rank as the most reliable.
            if figures["median"] == 0:
                undefined_reasons["robust_cv"] = ZERO_MEDIAN
            else:
                figures["robust_cv"] = robust_cv(values)
            if figures["mean"] == 0:
                undefined_reasons["cv"] = ZERO_MEAN
            else:
                figures["cv"] = std_dev / abs(figures["mean"])

    for name, value in figures.items():
        if value is None:
            # Keep a more specific reason if one was already given.
            undefined_reasons.setdefault(name, NO_READINGS if n == 0 else ONE_READING)
        elif math.isfinite(value):
            figures[name] = float(value)   # a plain float, not a numpy one, for JSON
        else:
            figures[name] = None
            undefined_reasons[name] = TOO_LARGE

    return Analysis(
        Statistics(n=n, **{k: figures[k] for k in ("mean", "median", "std_dev", "min", "max")}),
        Consistency(**{k: figures[k] for k in ("robust_cv", "cv", "sem", "mad")}),
        undefined_reasons,
    )
