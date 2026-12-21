"""analyse(): T-ANL-1 and T-ANL-2 (ANL-1, BON-2, BON-6)."""
import warnings

import pytest
from numpy.testing import assert_allclose

from src.analysis.statistics import (
    NO_READINGS, ONE_READING, TOO_LARGE, ZERO_MEAN, ZERO_MEDIAN, analyse)

# The known data set (test plan, section 2). Its outlier resembles Greenlee's readings.
KNOWN = [1, 2, 3, 4, 100]


# ----------------------------------------------------------------- T-ANL-1 ---

# Analyses the known data set; expects the five ANL-1 values from the test plan.
def test_statistics_of_the_known_data_set():
    stats = analyse(KNOWN).statistics
    assert stats.n == 5
    assert_allclose(stats.mean, 22)
    assert_allclose(stats.median, 3)
    assert_allclose(stats.std_dev, 43.6177, atol=5e-5)
    assert (stats.min, stats.max) == (1, 100)


# ----------------------------------------------------------------- T-ANL-2 ---

# Analyses the known data set; expects the precision figures from the test plan, and nothing undefined.
def test_consistency_of_the_known_data_set():
    analysis = analyse(KNOWN)
    assert_allclose(analysis.consistency.mad, 1)
    assert_allclose(analysis.consistency.robust_cv, 0.4942, atol=5e-5)
    assert_allclose(analysis.consistency.cv, 1.9826, atol=5e-5)
    assert_allclose(analysis.consistency.sem, 19.5064, atol=5e-5)
    assert analysis.undefined_reasons == {}


# Analyses equal values; expects zero spread, which is a result and not an undefined figure.
def test_equal_values_have_zero_spread():
    analysis = analyse([2.5, 2.5, 2.5])
    assert analysis.statistics.std_dev == 0
    assert (analysis.consistency.robust_cv, analysis.consistency.cv,
            analysis.consistency.sem, analysis.consistency.mad) == (0, 0, 0, 0)
    assert analysis.undefined_reasons == {}


# Analyses one value; expects its mean, median, min and max, and no measure of spread, with the reason.
def test_single_value_has_no_spread():
    analysis = analyse([4.0])
    stats = analysis.statistics
    assert (stats.n, stats.mean, stats.median, stats.min, stats.max) == (1, 4.0, 4.0, 4.0, 4.0)
    assert stats.std_dev is None
    assert analysis.undefined_reasons == dict.fromkeys(
        ("std_dev", "robust_cv", "cv", "sem", "mad"), ONE_READING)


# Analyses an empty list; expects every figure undefined, with the reason, and no numpy warning.
def test_empty_list_has_no_figures():
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        analysis = analyse([])
    assert analysis.statistics.n == 0
    assert analysis.statistics.mean is None and analysis.consistency.mad is None
    assert analysis.undefined_reasons == dict.fromkeys(
        ("mean", "median", "std_dev", "min", "max", "robust_cv", "cv", "sem", "mad"),
        NO_READINGS)


# Analyses data with a median of zero, then a mean of zero; expects only the figure divided by it undefined.
@pytest.mark.parametrize("values, name, reason", [
    ([0, 0, 0, 5], "robust_cv", ZERO_MEDIAN),
    ([-3, 1, 2], "cv", ZERO_MEAN),
])
def test_division_by_zero_is_undefined(values, name, reason):
    analysis = analyse(values)
    assert getattr(analysis.consistency, name) is None
    assert analysis.undefined_reasons == {name: reason}


# Analyses the known data set with its sign reversed; expects the same positive CVs, so it cannot rank first.
def test_negative_readings_give_positive_cvs():
    positive, negative = analyse(KNOWN).consistency, analyse([-v for v in KNOWN]).consistency
    assert_allclose([negative.robust_cv, negative.cv], [positive.robust_cv, positive.cv])


# Analyses values whose sum overflows a float; expects undefined figures instead of inf or nan.
def test_overflow_is_undefined():
    analysis = analyse([1.7e308, 1.7e308, 1.6e308])
    assert analysis.statistics.mean is None
    assert analysis.undefined_reasons["mean"] == TOO_LARGE
    assert analysis.statistics.max == 1.7e308


# Checks the type of each figure; expects plain Python numbers, which JSON can store.
def test_figures_are_plain_python_numbers():
    stats, consistency = analyse(KNOWN).statistics, analyse(KNOWN).consistency
    assert type(stats.n) is int
    for value in (stats.mean, stats.min, consistency.robust_cv, consistency.mad):
        assert type(value) is float
