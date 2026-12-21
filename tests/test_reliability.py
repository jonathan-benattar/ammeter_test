"""The bootstrap interval, the ranking and the verdict: T-BON-5 (BON-4, BON-5; design, section 3.7)."""
import warnings

import numpy as np
import pytest

from src.analysis import reliability
from src.analysis.reliability import (
    CLEAR_WINNER, NO_CLEAR_WINNER, NO_RANKING, assess, robust_cv_interval)
from src.analysis.statistics import NO_READINGS, ZERO_MEDIAN, analyse
from src.testing.sampler import ABORTED
from test_store import make_run

KNOWN_DATA = (1.0, 2.0, 3.0, 4.0, 100.0)   # test plan, section 2


def spread(cv, centre=10.0, count=60, seed=1):
    """Readings around ``centre`` whose robust CV is about ``cv``."""
    return tuple(np.random.default_rng(seed).normal(centre, cv * abs(centre), count))


def saved_run(name, values, **kwargs) -> dict:
    """The dictionary of a run of the ammeter ``name``; its method is "``name`` method"."""
    run = {**make_run(name=name, values=values, **kwargs).to_dict(), "run_id": f"id-{name}"}
    run["ammeter"] = {**run["ammeter"], "method": f"{name} method"}
    return run


def rank(*runs, resamples=500, confidence_level=0.95, seed=1):
    return assess(runs, resamples, confidence_level, seed)


# --------------------------------------------------------------- the interval ---

# Calculates an interval twice with one seed, and with another; expects the first two equal, not the third.
def test_seed_makes_the_interval_reproducible():
    values = spread(0.3)
    first = robust_cv_interval(values, 500, 0.95, seed=1)
    assert robust_cv_interval(values, 500, 0.95, seed=1) == first
    assert robust_cv_interval(values, 500, 0.95, seed=2) != first


# Takes a single resample; expects its robust CV as both ends, which shows that the number asked for is used.
def test_number_of_resamples_is_used():
    with warnings.catch_warnings():
        warnings.simplefilter("error")   # it is a valid setting, so no warning either
        low, high = robust_cv_interval(spread(0.3), 1, 0.95, seed=1)
    assert low == high


# Compares the interval with percentiles of resamples drawn here, without scipy; expects nearly the same.
@pytest.mark.parametrize("level, percentiles", [(0.95, (2.5, 97.5)), (0.8, (10, 90))])
def test_interval_encloses_the_confidence_level(level, percentiles):
    values = np.array(spread(0.3))
    picks = np.random.default_rng(9).integers(0, len(values), (4000, len(values)))
    figures = [analyse(values[row]).consistency.robust_cv for row in picks]
    interval = robust_cv_interval(values, 4000, level, seed=1)
    assert interval == pytest.approx(np.percentile(figures, percentiles), rel=0.05)


# Resamples in one piece and in small batches; expects a sensible interval from each, around the robust CV.
@pytest.mark.parametrize("batch_values", [1, 1_000_000])
def test_long_runs_are_resampled_in_batches(monkeypatch, batch_values):
    monkeypatch.setattr(reliability, "_MAX_BATCH_VALUES", batch_values)
    values = spread(0.3)
    low, high = robust_cv_interval(values, 300, 0.95, seed=1)
    assert low < analyse(values).consistency.robust_cv < high


# Uses the shortest possible run, equal readings, and negative ones; expects finite limits that are not negative.
@pytest.mark.parametrize("values", [(1.0, 3.0), (5.0, 5.0, 5.0), KNOWN_DATA, tuple(-v for v in KNOWN_DATA)])
def test_interval_of_awkward_readings(values):
    low, high = robust_cv_interval(values, 500, 0.95, seed=1)
    assert 0 <= low <= high < float("inf")


# Has a median of zero in few resamples, then in many; expects limits in the first case, None in the second.
def test_resamples_with_a_median_of_zero():
    few = (0.0, 0.0, 0.0, *range(1, 13))
    assert robust_cv_interval(few, 2000, 0.95, seed=1) is not None
    # The robust CV of the first really is undefined in some resamples.
    picks = np.random.default_rng(1).choice(few, (100_000, len(few)))
    assert (np.median(picks, axis=1) == 0).any()
    assert robust_cv_interval((0.0, 0.0, 1.0, 1.0), 2000, 0.95, seed=1) is None


# Gives fewer than two readings, and readings too large to calculate with; expects None, not an error.
@pytest.mark.parametrize("values", [(), (1.0,), (1e308, 1.1e308, -1e308, 1.7e308)])
def test_interval_that_cannot_be_calculated(values):
    assert robust_cv_interval(values, 200, 0.95, seed=1) is None


# --------------------------------------------------- the ranking and the winner ---

# Compares three clearly separated data sets, of very different scales, in every order; expects the most
# precise one to win, with its method, whatever the order.
@pytest.mark.parametrize("order", [(0, 1, 2), (2, 1, 0), (1, 2, 0)])
def test_clear_winner(order):
    runs = [saved_run("a", spread(0.02, centre=70)), saved_run("b", spread(0.2, centre=0.03)),
            saved_run("c", spread(0.9, centre=-1))]
    result = rank(*(runs[i] for i in order))
    assert result.outcome == CLEAR_WINNER
    assert (result.winner.name, result.winner.method, result.winner.run_id) == ("a", "a method", "id-a")
    assert [(run.rank, run.name) for run in result.ranking] == [(1, "a"), (2, "b"), (3, "c")]
    for ranked, run in zip(result.ranking, runs):
        assert ranked.robust_cv == run["consistency"]["robust_cv"]
        assert ranked.interval[0] <= ranked.robust_cv <= ranked.interval[1]


# Compares two near-identical data sets, with a much worse third one; expects no winner.
def test_no_clear_winner():
    values = spread(0.2)
    result = rank(saved_run("a", values), saved_run("b", (*values[:-1], values[-1] * 1.001)),
                  saved_run("c", spread(0.9)))
    assert (result.outcome, result.winner) == (NO_CLEAR_WINNER, None)
    assert len(result.ranking) == 3


# Sets intervals that touch, are apart, or are missing; expects a winner only when they are apart.
@pytest.mark.parametrize("first, second, outcome", [
    ((0.1, 0.2), (0.3, 0.4), CLEAR_WINNER),
    ((0.1, 0.2), (0.2, 0.4), NO_CLEAR_WINNER),
    ((0.1, 0.5), (0.2, 0.3), NO_CLEAR_WINNER),
    (None, (0.2, 0.3), NO_CLEAR_WINNER),
    ((0.1, 0.2), None, NO_CLEAR_WINNER),
])
def test_winner_needs_separate_intervals(monkeypatch, first, second, outcome):
    intervals = iter([first, second])
    monkeypatch.setattr(reliability, "robust_cv_interval", lambda *args: next(intervals))
    assert rank(saved_run("a", spread(0.1)), saved_run("b", spread(0.3))).outcome == outcome


# Adds failed readings to a run; expects its interval to come from the good readings only.
def test_failed_readings_are_left_out():
    values = spread(0.2, count=20)
    run = saved_run("a", (*values, 0.0), errors={20: "EmptyReplyError: x"})
    [ranked] = rank(run).ranking
    assert ranked.interval == robust_cv_interval(values, 500, 0.95, seed=1)


# Compares a run with others, then with none; expects the same interval.
def test_interval_does_not_depend_on_the_other_runs():
    a, b = saved_run("a", spread(0.2)), saved_run("b", spread(0.5, seed=2))
    assert rank(b, a).ranking[0].interval == rank(a).ranking[0].interval


# Adds runs whose robust CV is undefined; expects them listed with the reason, and the others still ranked.
def test_run_that_cannot_be_ranked():
    result = rank(saved_run("dead", (1.0, 1.0), errors={0: "x: y", 1: "x: y"}, status=ABORTED),
                  saved_run("a", spread(0.02)), saved_run("zero", (-1.0, 0.0, 2.0)),
                  saved_run("b", spread(0.5)))
    assert [(run.name, run.method, run.reason) for run in result.not_ranked] == [
        ("dead", "dead method", NO_READINGS), ("zero", "zero method", ZERO_MEDIAN)]
    assert [run.name for run in result.ranking] == ["a", "b"]
    assert result.outcome == CLEAR_WINNER


# Leaves one run that can be ranked, then none; expects no ranking possible, and no winner.
@pytest.mark.parametrize("good", [1, 0])
def test_no_ranking_possible(good):
    zero = [saved_run(name, (-1.0, 0.0, 2.0)) for name in ("y", "z")]
    result = rank(*zero, *[saved_run("a", spread(0.02))][:good])
    assert (result.outcome, result.winner) == (NO_RANKING, None)
    assert (len(result.ranking), len(result.not_ranked)) == (good, 2)
