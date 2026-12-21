"""Plots of runs and comparisons, as PNG files (BON-1; design, section 3.9).

A run gets a time series, a histogram and a timing plot. A comparison gets a
normalised box plot and the robust CVs with their intervals. To add a plot, write
a function that draws on the given axes, add it to ``RUN_PLOTS`` or
``COMPARISON_PLOTS``, and add its name to ``PLOT_TYPES`` in ``src/utils/config.py``.

The figures are made with ``Figure`` directly, not with ``pyplot``. Saving one
as PNG then always uses matplotlib's Agg backend, so no window is opened and no
display is needed (D8), and the settings of a program that uses the framework
do not change.

Import this module only when plots are drawn: matplotlib and seaborn take
about half a second to load, which ``list`` and ``show`` do not need.
"""
import logging
import math
import warnings
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence

import matplotlib
import numpy as np
import pandas as pd
import seaborn as sns
from matplotlib.axes import Axes
from matplotlib.figure import Figure

from src.reporting.text import confidence_level_text, one_run_each

_log = logging.getLogger(__name__)

_DATA = "#257de0"         # everything measured; one colour, because the axes name the ammeters
_FAILED = "#dc3c3d"       # failed readings, which also have their own marker
_INK = "#191919"
_SECONDARY_INK = "#666666"
_GRID = "#e7e7e7"
_AXIS = "#c2c2c2"

_STYLE = {
    "font.size": 10,
    "text.color": _INK,
    "axes.labelcolor": _SECONDARY_INK,
    "axes.edgecolor": _AXIS,
    "axes.grid": True,
    "axes.axisbelow": True,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "grid.color": _GRID,
    "grid.linewidth": 0.8,
    "xtick.color": _SECONDARY_INK,
    "ytick.color": _SECONDARY_INK,
    "legend.frameon": False,
}
_WIDTH_IN, _HEIGHT_IN, _DPI = 8.0, 4.5, 150

# More bars than this cannot be told apart. The usual rule for the width of a
# bar can ask for many thousands when a few readings are extreme.
_MAX_BINS = 60

# Above this ratio of the largest to the smallest normalised reading, a linear
# axis would squeeze every other box into a line.
_LOG_SCALE_RATIO = 20


def draw_run_plots(run: Dict[str, Any], plot_types: Sequence[str], directory: Path) -> None:
    """Draw the chosen plots of one run in ``directory``, as ``<plot type>.png``.

    ``run`` is a dictionary as returned by ``run_test()``. Types that belong to
    a comparison are ignored. A plot that cannot be drawn is left out, with a
    warning that names it.
    """
    title = f"run {run['run_id']}"
    for name, draw in RUN_PLOTS.items():
        if name in plot_types:
            _save(directory / f"{name}.png", name, title, lambda ax: draw(ax, run))


def draw_comparison_plots(comparison: Dict[str, Any], runs: Sequence[Dict[str, Any]],
                          plot_types: Sequence[str], directory: Path) -> None:
    """Draw the chosen plots of a comparison; works like ``draw_run_plots()``.

    ``runs`` holds the runs compared, whose readings the comparison does not contain.
    """
    title = f"comparison {comparison['comparison_id']}"
    height = max(_HEIGHT_IN, 1.5 + 0.6 * len(runs))   # one row for each run
    for name, draw in COMPARISON_PLOTS.items():
        if name in plot_types:
            _save(directory / f"{name}.png", name, title,
                  lambda ax: draw(ax, comparison, runs), height)


def _save(path: Path, name: str, title: str, draw: Callable[[Axes], None],
          height: float = _HEIGHT_IN) -> None:
    """Draw one plot and save it, or warn that it is missing."""
    try:
        with matplotlib.rc_context(_STYLE), warnings.catch_warnings():
            # Extreme readings can overflow. If that spoils the plot, the
            # warning below says so; numpy's own would only repeat it.
            warnings.simplefilter("ignore", RuntimeWarning)
            figure = Figure(figsize=(_WIDTH_IN, height))
            axes = figure.add_subplot()
            draw(axes)
            axes.set_title(f"{axes.get_title()}\n", loc="center", fontsize=12)
            axes.annotate(title, (0.5, 1), xytext=(0, 6), xycoords="axes fraction",
                          textcoords="offset points", ha="center", fontsize=8,
                          color=_SECONDARY_INK)
            # "tight" makes room for long labels, such as run IDs.
            figure.savefig(path, format="png", dpi=_DPI, bbox_inches="tight", facecolor="white")
    except Exception as err:   # whatever it is, it must not cost the results
        path.unlink(missing_ok=True)   # it may be incomplete
        _log.warning("the %s plot of %s could not be drawn: %s: %s",
                     name, title, type(err).__name__, err)


# --- one run ------------------------------------------------------------------

def _time_series(ax: Axes, run: Dict[str, Any]) -> None:
    """Readings against time, with failed readings marked."""
    readings = run["readings"]
    failed = readings[readings["value_a"].isna()]
    # A failed reading is nan, which leaves a gap in the line.
    ax.plot(readings["actual_s"], readings["value_a"], color=_DATA, linewidth=1.2, marker="o",
            markersize=_marker_size(len(readings)), label="Reading")
    if len(failed):
        # It has no value, so mark its time just above the time axis.
        ax.plot(failed["actual_s"], [0.02] * len(failed), color=_FAILED, linestyle="none",
                marker="x", markersize=7, markeredgewidth=1.8, clip_on=False,
                transform=ax.get_xaxis_transform(), label=f"Failed reading ({len(failed)})")
        _legend(ax)
    ax.set_title(f"{run['ammeter']['name']}: readings over time")
    ax.set_xlabel("Time from the start (s)")
    ax.set_ylabel("Current (A)")


def _histogram(ax: Axes, run: Dict[str, Any]) -> None:
    """Distribution of the readings, with a density curve, the mean and the median."""
    ax.set_title(f"{run['ammeter']['name']}: distribution of the readings")
    ax.set_xlabel("Current (A)")
    ax.set_ylabel("Number of readings")
    values = run["readings"]["value_a"].dropna().to_numpy()
    if not len(values):
        _say(ax, "No successful readings")
        return
    # seaborn leaves out the density curve if all the readings are equal.
    sns.histplot(x=values, bins=_bin_count(values), kde=True, color=_DATA, edgecolor="white", ax=ax)
    for name, line in (("mean", "-"), ("median", "--")):
        value = run["statistics"][name]
        if value is not None:
            ax.axvline(value, color=_INK, linewidth=1.5, linestyle=line,
                       label=f"{name.capitalize()}: {value:.4g} A")
    _legend(ax)


def _timing(ax: Axes, run: Dict[str, Any]) -> None:
    """Lateness of each sample. If timing error built up, the points would climb."""
    readings = run["readings"]
    lateness_ms = (readings["actual_s"] - readings["scheduled_s"]) * 1000
    ax.plot(readings["scheduled_s"], lateness_ms, color=_DATA, linestyle="none", marker="o",
            markersize=_marker_size(len(readings)), clip_on=False, label="Sample")
    mean = lateness_ms.mean()
    ax.axhline(mean, color=_SECONDARY_INK, linewidth=1.5, linestyle="--",
               label=f"Mean: {mean:.4g} ms")
    ax.set_ylim(0, lateness_ms.max() * 1.1 or 1)   # "or 1": no sample was late
    _legend(ax)
    ax.set_title(f"{run['ammeter']['name']}: lateness of each sample")
    ax.set_xlabel("Due time from the start (s)")
    ax.set_ylabel("Sent after the due time (ms)")


# --- a comparison ---------------------------------------------------------------

def _comparison_boxplot(ax: Axes, comparison: Dict[str, Any],
                        runs: Sequence[Dict[str, Any]]) -> None:
    """The readings of every run, each divided by its run's median, on one axis."""
    ax.set_title("Spread of the readings, relative to each median")
    labels, left_out, parts = [], [], []
    for run in runs:
        label = _label(comparison, run["ammeter"]["name"], run["run_id"])
        median = run["statistics"]["median"]
        if not median:   # None or zero
            left_out.append(label)
            continue
        labels.append(label)
        parts.append(pd.DataFrame({
            "ratio": run["readings"]["value_a"].dropna().to_numpy() / median, "run": label}))
    if parts:
        data = pd.concat(parts, ignore_index=True)
        options = dict(data=data, x="ratio", y="run", order=labels, orient="h", ax=ax)
        # The readings are drawn over the box, so it does not mark outliers again.
        sns.boxplot(**options, color="#cce3fd", width=0.5, showfliers=False, linewidth=1.2)
        sns.stripplot(**options, color=_DATA, size=_marker_size(len(data) // len(parts)),
                      alpha=0.5, jitter=0.15)
        low, high = data["ratio"].min(), data["ratio"].max()
        scale = ""
        if low > 0 and high / low > _LOG_SCALE_RATIO:
            ax.set_xscale("log")
            ax.xaxis.set_major_formatter(lambda value, position: f"{value:g}")
            scale = ", logarithmic scale"
        ax.axvline(1, color=_SECONDARY_INK, linewidth=1.5, linestyle="--", zorder=0.5)
        ax.set_xlabel(f"Reading ÷ median of the run (1 = the median){scale}")
        ax.set_ylabel("")
    else:
        _say(ax, "No run has a median to divide by")
    _note(ax, "Left out, because the median is zero or undefined", left_out)


def _robust_cv(ax: Axes, comparison: Dict[str, Any], runs: Sequence[Dict[str, Any]]) -> None:
    """The ranking: each robust CV with its confidence interval, the best at the top."""
    level = confidence_level_text(comparison)
    ax.set_title(f"Robust CV with {level} confidence intervals")
    ranking = comparison["ranking"]
    for position, run in enumerate(ranking):
        value, interval = run["robust_cv"], run["interval"]
        text = f"{value:.3g}"
        if interval is None:
            text += " (interval undefined)"
        else:
            # Drawn from end to end, not as distances from the point: a
            # percentile interval need not contain the point.
            ax.plot(interval, [position] * 2, color=_DATA, linewidth=2, marker="|",
                    markersize=12, markeredgewidth=2)
        ax.plot(value, position, color=_DATA, marker="o", markersize=9, markeredgecolor="white",
                markeredgewidth=1.5)
        ax.annotate(text, (value, position), xytext=(0, 9), textcoords="offset points",
                    ha="center", color=_INK)
    if ranking:
        ax.set_yticks(range(len(ranking)))
        ax.set_yticklabels([f"{run['rank']}. {_label(comparison, run['name'], run['run_id'])}"
                            for run in ranking])
        ax.set_ylim(len(ranking) - 0.5, -0.5)   # downwards: rank 1 at the top
        ax.set_xlim(left=0)
        ax.grid(False, axis="y")
        ax.set_xlabel("Robust CV (lower is more reliable)")
    else:
        _say(ax, "No run has a defined robust CV")
    _note(ax, "Not ranked", [_label(comparison, run["name"], run["run_id"])
                             for run in comparison["not_ranked"]])


# --- shared parts ---------------------------------------------------------------

def _label(comparison: Dict[str, Any], name: str, run_id: str) -> str:
    """The ammeter's name, or the run ID if an ammeter has several runs."""
    return name if one_run_each(comparison) else run_id


def _marker_size(count: int) -> float:
    """Smaller markers for more readings, so that they do not merge."""
    return min(6.0, max(2.0, 60 / math.sqrt(count)))


def _bin_count(values: np.ndarray) -> int:
    """Number of bars: the larger of the Freedman-Diaconis and Sturges rules, up to a limit."""
    sturges = math.ceil(math.log2(len(values))) + 1
    q1, q3 = np.percentile(values, [25, 75])
    width = 2 * (q3 - q1) / len(values) ** (1 / 3)
    bars = np.ptp(values) / width if width > 0 else 0
    return max(sturges, math.ceil(min(bars, _MAX_BINS)))


def _legend(ax: Axes) -> None:
    # Beside the axes, where it cannot cover a reading.
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), borderaxespad=0)


def _say(ax: Axes, message: str) -> None:
    """Write why there is nothing to draw."""
    ax.set_xticks([])
    ax.set_yticks([])
    ax.text(0.5, 0.5, message, transform=ax.transAxes, ha="center", va="center",
            color=_SECONDARY_INK)


def _note(ax: Axes, reason: str, labels: List[str]) -> None:
    """Name the runs that the plot does not show, under it."""
    if labels:
        ax.annotate(f"{reason}: {', '.join(labels)}", (0, 0), xytext=(0, -48),
                    xycoords="axes fraction", textcoords="offset points", fontsize=8,
                    color=_SECONDARY_INK)


RUN_PLOTS: Dict[str, Callable[[Axes, Dict[str, Any]], None]] = {
    "time_series": _time_series,
    "histogram": _histogram,
    "timing": _timing,
}
COMPARISON_PLOTS: Dict[str, Callable[[Axes, Dict[str, Any], Sequence[Dict[str, Any]]], None]] = {
    "comparison_boxplot": _comparison_boxplot,
    "robust_cv": _robust_cv,
}
