"""Plots: T-BON-1.

The drawing functions are called with axes of their own, so that a test can
check what is drawn, and through the framework, to check the files.
"""
import logging
import subprocess
import sys

import matplotlib
import numpy as np
import pytest
from matplotlib import pyplot
from matplotlib.figure import Figure
from PIL import Image

from Ammeters.Entes_Ammeter import EntesAmmeter
from conftest import REPO_ROOT, framework_config
from src.reporting import plots
from src.simulation.faults import FaultyEmulator
from src.testing.test_framework import AmmeterTestFramework
from src.utils.config import PLOT_TYPES
from test_comparison import save, save_three
from test_reliability import spread
from test_store import make_run

ALL_PLOTS = {"visualization": {"enabled": True}}
FAILED = {1: "EmptyReplyError: x", 3: "EmptyReplyError: x"}


@pytest.fixture
def framework(in_tmp_path):
    """A framework that draws every plot."""
    with AmmeterTestFramework(str(framework_config(in_tmp_path, analysis=ALL_PLOTS))) as framework:
        yield framework


def drawn(draw, *args):
    """The axes on which ``draw`` has drawn."""
    ax = Figure().add_subplot()
    draw(ax, *args)
    return ax


def line(ax, label):
    """The one line whose legend entry starts with ``label``."""
    [found] = [item for item in ax.get_lines() if str(item.get_label()).startswith(label)]
    return found


def texts(ax) -> str:
    return "\n".join(item.get_text() for item in ax.texts)


def tick_labels(ax) -> list:
    return [item.get_text() for item in ax.get_yticklabels()]


def assert_pngs(directory, names) -> None:
    """``directory`` holds exactly these plots, each an image with something on it."""
    assert sorted(path.name for path in directory.iterdir()) == sorted(f"{name}.png" for name in names)
    for path in directory.iterdir():
        with Image.open(path) as image:
            assert image.format == "PNG"
            assert min(image.size) > 300
            assert len(image.convert("RGB").getcolors(maxcolors=2 ** 24)) > 10


def warnings_in(caplog) -> list:
    return [record.getMessage() for record in caplog.records if record.levelno >= logging.WARNING]


def style_settings() -> dict:
    """matplotlib's settings, except the backend: reading that one loads a library that opens windows."""
    return {key: matplotlib.rcParams[key] for key in matplotlib.rcParams if key != "backend"}


def plot_files(directory) -> list:
    return sorted(path.stem for path in directory.glob("plots/*"))


# ------------------------------------------------------------------ the files ---

# Runs a test and a comparison with the default plots; expects every type written once, where it belongs, and
# pyplot, the style and the console left alone.
def test_every_plot_type_is_written(framework, capsys, caplog):
    before = style_settings()
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = framework_config(framework.store.runs_dir.parents[1], {"entes": emulator.port},
                                  emulators={"start": False}, analysis=ALL_PLOTS)
        with AmmeterTestFramework(str(config)) as measuring:
            run = measuring.run_test("entes")
    comparison = framework.compare(save_three(framework))
    assert set(plots.RUN_PLOTS) | set(plots.COMPARISON_PLOTS) == set(PLOT_TYPES)
    assert_pngs(framework.store.runs_dir / run["run_id"] / "plots", plots.RUN_PLOTS)
    assert_pngs(framework.store.comparisons_dir / comparison["comparison_id"] / "plots",
                plots.COMPARISON_PLOTS)
    assert pyplot.get_fignums() == []
    assert style_settings() == before
    assert capsys.readouterr().err == "" and warnings_in(caplog) == []


# Turns plots off in three ways; expects no plots folder, for a run or a comparison.
@pytest.mark.parametrize("visualization", [
    {"enabled": False}, {"plot_types": []}, {"enabled": False, "plot_types": ["timing"]}])
def test_no_plots(in_tmp_path, visualization):
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = framework_config(in_tmp_path, {"entes": emulator.port}, emulators={"start": False},
                                  analysis={"visualization": visualization})
        with AmmeterTestFramework(str(config)) as framework:
            runs = [framework.run_test("entes") for _ in range(2)]
            framework.compare(runs)
    assert not list((in_tmp_path / "results").glob("*/*/plots"))


# Chooses only a plot of runs; expects no empty plots folder in a comparison.
def test_no_empty_plots_folder(in_tmp_path):
    config = framework_config(in_tmp_path, analysis={"visualization": {"plot_types": ["timing"]}})
    with AmmeterTestFramework(str(config)) as framework:
        framework.compare(save_three(framework))
    [directory] = framework.store.comparisons_dir.iterdir()
    assert not (directory / "plots").exists()


# Saves every plot; expects each to name its run or comparison, so that an image on its own can be traced.
def test_plots_name_what_they_show(framework, monkeypatch, tmp_path):
    shown = {}
    monkeypatch.setattr(Figure, "savefig",
                        lambda self, path, **kwargs: shown.update({path.stem: texts(self.axes[0])}))
    runs = save_three(framework)
    comparison = framework.compare(runs)
    shown.clear()
    plots.draw_run_plots(runs[0], PLOT_TYPES, tmp_path)
    plots.draw_comparison_plots(comparison, runs, PLOT_TYPES, tmp_path)
    assert set(shown) == set(PLOT_TYPES)
    for name, text in shown.items():
        assert (f"run {runs[0]['run_id']}" if name in plots.RUN_PLOTS
                else f"comparison {comparison['comparison_id']}") in text


# Makes one plot fail, after it has written part of its file; expects the others, the saved run, and a warning
# naming the plot and the run.
def test_failed_plot_does_not_lose_the_run(framework, monkeypatch, caplog):
    savefig = Figure.savefig

    def fail_on_histogram(self, path, **kwargs):
        if path.stem == "histogram":
            path.write_bytes(b"part")
            raise OSError("disk full")
        savefig(self, path, **kwargs)

    monkeypatch.setattr(Figure, "savefig", fail_on_histogram)
    run = framework.store.save(make_run(), plots=lambda saved, directory: plots.draw_run_plots(
        saved, PLOT_TYPES, directory))
    directory = framework.store.runs_dir / run.run_id
    assert plot_files(directory) == ["time_series", "timing"]
    assert (f"the histogram plot of run {run.run_id} could not be drawn: OSError: disk full"
            in caplog.text)
    assert len(framework.store.load(run.run_id)["readings"]) == 4


# Makes every plot of a comparison fail; expects it saved without a plots folder, and a warning for each.
def test_all_plots_fail(framework, monkeypatch, caplog):
    for name in plots.COMPARISON_PLOTS:
        monkeypatch.setitem(plots.COMPARISON_PLOTS, name, lambda *args: 1 / 0)
    comparison = framework.compare(save_three(framework))
    directory = framework.store.comparisons_dir / comparison["comparison_id"]
    assert {path.name for path in directory.iterdir()} == {"comparison.json", "comparison.csv", "report.md"}
    assert caplog.text.count("could not be drawn: ZeroDivisionError") == 2


# Makes the plotting code itself fail to start, as if a library were broken; expects the comparison saved.
def test_broken_plotting_library_does_not_lose_the_results(framework, monkeypatch, caplog):
    def broken(*args):
        raise ImportError("no seaborn")

    monkeypatch.setattr(plots, "draw_comparison_plots", broken)
    comparison = framework.compare(save_three(framework))
    directory = framework.store.comparisons_dir / comparison["comparison_id"]
    assert (directory / "report.md").exists() and not (directory / "plots").exists()
    assert (f"the plots of comparison {comparison['comparison_id']} could not be made"
            in caplog.text and "no seaborn" in caplog.text)


# Loads the command line; expects matplotlib not loaded, because list and show draw nothing.
def test_plotting_libraries_are_loaded_only_when_needed():
    code = "import sys, src.__main__; sys.exit('matplotlib' in sys.modules or 'seaborn' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, timeout=60).returncode == 0


# ------------------------------------------------------------------- one run ---

# Draws a run with two failed readings; expects each reading at its time, gaps for the failed ones, and their
# times marked.
def test_time_series():
    run = make_run(values=(1.0, 2.0, 3.0, 4.0), errors=FAILED).to_dict()
    ax = drawn(plots._time_series, run)
    readings = line(ax, "Reading")
    np.testing.assert_array_equal(readings.get_xdata(), run["readings"]["actual_s"])
    np.testing.assert_array_equal(readings.get_ydata(), [1.0, np.nan, 3.0, np.nan])
    failed = line(ax, "Failed reading (2)")
    np.testing.assert_array_equal(failed.get_xdata(), run["readings"]["actual_s"][[1, 3]])
    # Marked just above the time axis, whatever the size of the readings.
    ax.get_ylim()   # makes matplotlib fit the axes to the data first
    x, y = failed.get_transform().transform(failed.get_xydata()[0])
    assert ax.transAxes.inverted().transform((x, y))[1] == pytest.approx(0.02)
    assert ax.get_legend() is not None
    assert "greenlee" in ax.get_title()


# Draws a run without failed readings; expects no mark and no legend for them.
def test_time_series_without_failures():
    ax = drawn(plots._time_series, make_run().to_dict())
    assert len(ax.get_lines()) == 1 and ax.get_legend() is None


# Draws short and long runs; expects smaller markers for more readings, within limits.
@pytest.mark.parametrize("count, size", [(4, 6), (400, 3), (2000, 2)])
def test_markers_shrink_with_the_number_of_readings(count, size):
    ax = drawn(plots._time_series, make_run(values=(1.0,) * count).to_dict())
    assert line(ax, "Reading").get_markersize() == size


# Draws the distribution of a run; expects every good reading counted, a density curve, and both marks in place.
def test_histogram():
    run = make_run(values=(1.0, 2.0, 3.0, 4.0, 100.0), errors={3: "EmptyReplyError: x"}).to_dict()
    ax = drawn(plots._histogram, run)
    assert sum(bar.get_height() for bar in ax.patches) == 4
    assert line(ax, "Mean: 26.5 A").get_xdata()[0] == 26.5
    assert line(ax, "Median: 2.5 A").get_xdata()[0] == 2.5
    assert len(ax.get_lines()) == 3
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Current (A)", "Number of readings")

    run["statistics"]["mean"] = None   # undefined, because the sum overflows
    ax = drawn(plots._histogram, run)
    assert [text.get_text() for text in ax.get_legend().get_texts()] == ["Median: 2.5 A"]


# Draws readings near the largest possible number; expects one warning for each plot that is missing, the others
# drawn, and none of numpy's own warnings.
def test_readings_that_overflow(tmp_path, caplog, recwarn):
    plots.draw_run_plots(make_run(values=(1e308, -1e308, 1e308)).to_dict(), PLOT_TYPES, tmp_path)
    missing = set(plots.RUN_PLOTS) - {path.stem for path in tmp_path.iterdir()}
    assert "timing" not in missing and "histogram" in missing
    assert len(warnings_in(caplog)) == len(missing)
    assert not [w for w in recwarn if issubclass(w.category, RuntimeWarning)]


# Draws readings that are equal, nearly equal, extreme, a single one, and none; expects a plot without a
# warning each time, and a limited number of bars.
@pytest.mark.parametrize("values, bars", [
    ((2.0,) * 5, None), ((1.0, 1.0 + 1e-15, 1.0), None), ((5.0,), None),
    ((*np.linspace(1, 2, 200), 1e9), 60), ((*np.linspace(1, 2, 200),), 9),
])
def test_histogram_of_awkward_readings(tmp_path, caplog, recwarn, values, bars):
    run = make_run(values=values).to_dict()
    ax = drawn(plots._histogram, run)
    if bars is not None:
        assert len(ax.patches) == bars
    plots.draw_run_plots(run, PLOT_TYPES, tmp_path)
    assert_pngs(tmp_path, plots.RUN_PLOTS)
    assert caplog.text == "" and not list(recwarn)


# Draws readings with a long tail, like Greenlee's; expects a logarithmic axis that says so, with plain numbers,
# every reading counted in bars sized for that axis, and the plot saved without a warning.
def test_histogram_of_a_long_tail(tmp_path, caplog):
    values = (*np.geomspace(0.05, 0.2, 200), 30.0, 45.0)
    run = make_run(values=values).to_dict()
    ax = drawn(plots._histogram, run)
    assert ax.get_xscale() == "log"
    assert ax.get_xlabel() == "Current (A), logarithmic scale"
    assert sum(bar.get_height() for bar in ax.patches) == len(values)
    # Counted from the logarithms of the readings; the readings themselves would ask for the most, 60.
    assert len(ax.patches) == 29
    assert ax.xaxis.get_major_formatter()(10, 0) == "10"
    assert line(ax, "Median").get_xdata()[0] == pytest.approx(np.median(values))
    plots.draw_run_plots(run, PLOT_TYPES, tmp_path)
    assert_pngs(tmp_path, plots.RUN_PLOTS)
    assert caplog.text == ""


# Draws readings evenly or normally spread, and a long tail that includes zero or a negative reading; expects a
# linear axis, because the spread is normal, or because a logarithmic axis cannot show the readings.
@pytest.mark.parametrize("values", [
    tuple(np.linspace(5, 200, 200)),
    tuple(np.random.default_rng(1).normal(10, 1, 500)),
    (*np.geomspace(0.05, 0.2, 200), 45.0, 0.0),
    (*np.geomspace(0.05, 0.2, 200), 45.0, -1.0),
])
def test_histogram_stays_linear(values):
    ax = drawn(plots._histogram, make_run(values=values).to_dict())
    assert ax.get_xscale() == "linear" and ax.get_xlabel() == "Current (A)"


def late_run(lateness_ms):
    """A run whose samples are sent this many milliseconds after their due times."""
    run = make_run(values=(1.0,) * len(lateness_ms)).to_dict()
    run["readings"]["actual_s"] = run["readings"]["scheduled_s"] + np.asarray(lateness_ms) / 1000
    return run


# Draws 400 samples 0.1 ms late and two 8 ms late; expects the axis cut at twice the usual lateness, the two
# marked at the top with their number and the largest lateness, and the mean shown.
def test_timing_cuts_the_axis_for_a_few_late_samples():
    lateness = [0.1] * 400
    lateness[50] = lateness[300] = 8.0
    run = late_run(lateness)
    ax = drawn(plots._timing, run)
    assert ax.get_ylim() == (0, pytest.approx(0.2))
    assert len(line(ax, "Sample").get_ydata()) == 398
    later = line(ax, "Later than 0.2 ms: 2, up to 8 ms")
    np.testing.assert_allclose(later.get_xdata(), run["readings"]["scheduled_s"][[50, 300]])
    np.testing.assert_allclose(later.get_ydata(), [0.2, 0.2])
    assert line(ax, "Mean").get_ydata()[0] == pytest.approx(np.mean(lateness))


# Draws one sample so late that it raises the mean above twice the usual lateness; expects the mean still in view.
def test_timing_keeps_the_mean_in_view():
    lateness = [0.1] * 400
    lateness[7] = 10_000.0
    ax = drawn(plots._timing, late_run(lateness))
    mean = line(ax, "Mean").get_ydata()[0]
    assert mean < ax.get_ylim()[1] < 10_000
    assert len(line(ax, "Later than").get_xdata()) == 1


# Draws samples whose lateness varies a little, and samples all on time but one; expects the axis not cut, because
# no sample stands out, or because there is no usual lateness to compare with.
@pytest.mark.parametrize("lateness", [list(np.linspace(0.1, 0.4, 400)), [0.0] * 399 + [5.0]])
def test_timing_axis_not_cut(lateness):
    ax = drawn(plots._timing, late_run(lateness))
    assert ax.get_ylim()[1] == pytest.approx(max(lateness) * 1.1)
    assert not [item for item in ax.get_lines() if str(item.get_label()).startswith("Later")]


# Draws a run in which every reading failed; expects each plot, and the histogram to say why it is empty.
def test_run_without_readings(tmp_path, caplog):
    run = make_run(values=(1.0, 1.0), errors={0: "EmptyReplyError: x", 1: "EmptyReplyError: x"}).to_dict()
    assert "No successful readings" in texts(drawn(plots._histogram, run))
    plots.draw_run_plots(run, PLOT_TYPES, tmp_path)
    assert_pngs(tmp_path, plots.RUN_PLOTS)
    assert caplog.text == ""


# Draws the timing of a run; expects the lateness of every sample in ms, failed ones included, and the mean.
def test_timing():
    run = make_run(errors=FAILED).to_dict()
    run["readings"]["actual_s"] = run["readings"]["scheduled_s"] + [0.001, 0.002, 0.003, 0.006]
    ax = drawn(plots._timing, run)
    np.testing.assert_allclose(line(ax, "Sample").get_ydata(), [1, 2, 3, 6])
    np.testing.assert_allclose(line(ax, "Sample").get_xdata(), [0, 0.1, 0.2, 0.3])
    assert line(ax, "Mean: 3 ms").get_ydata()[0] == pytest.approx(3)
    assert ax.get_ylim()[0] == 0


# Draws samples that are all equally late, a little or a lot, and all on time; expects the points below the top
# edge, the mean written in full, and no warning.
@pytest.mark.parametrize("lateness, mean", [(0.002, "2"), (2.836, "2836"), (0.0, "0")])
def test_timing_of_equal_samples(recwarn, lateness, mean):
    run = make_run().to_dict()
    run["readings"]["actual_s"] = run["readings"]["scheduled_s"] + lateness
    ax = drawn(plots._timing, run)
    assert ax.get_ylim()[1] > line(ax, "Sample").get_ydata().max() * 1.05
    assert line(ax, "Mean").get_label() == f"Mean: {mean} ms"
    assert not list(recwarn)


# -------------------------------------------------------------- a comparison ---

# Draws runs of very different size; expects each reading divided by its own median, on a linear axis.
def test_boxplot_is_normalised(framework):
    runs = save_three(framework)
    ax = drawn(plots._comparison_boxplot, framework.compare(runs), runs)
    assert tick_labels(ax) == ["greenlee", "entes", "circutor"]
    points = [collection.get_offsets()[:, 0] for collection in ax.collections]
    assert len(points) == 3
    for run, shown in zip(runs, points):
        expected = run["readings"]["value_a"] / run["statistics"]["median"]
        np.testing.assert_allclose(np.sort(shown), np.sort(expected))
    assert ax.get_xscale() == "linear" and "logarithmic" not in ax.get_xlabel()
    [median] = [item for item in ax.get_lines() if item.get_linestyle() == "--"]
    assert list(median.get_xdata()) == [1, 1]   # where every run's median is


# Adds an extreme reading, and then a negative one or a zero; expects a logarithmic axis, which says so, only
# for the first.
@pytest.mark.parametrize("extra, scale", [((500.0,), "log"), ((500.0, -1.0), "linear"), ((500.0, 0.0), "linear")])
def test_boxplot_scale(framework, extra, scale):
    runs = [save(framework, "greenlee", (*spread(0.2), *extra)), save(framework, "entes")]
    ax = drawn(plots._comparison_boxplot, framework.compare(runs), runs)
    assert ax.get_xscale() == scale
    assert ("logarithmic scale" in ax.get_xlabel()) == (scale == "log")


# Includes a run whose median is zero and one without readings; expects them named, not drawn.
def test_boxplot_names_the_runs_left_out(framework):
    failed = {0: "EmptyReplyError: x", 1: "EmptyReplyError: x"}
    runs = [save(framework), save(framework, "zero", (-1.0, 0.0, 2.0)),
            save(framework, "dead", (1.0, 1.0), errors=failed)]
    comparison = framework.compare(runs)
    ax = drawn(plots._comparison_boxplot, comparison, runs)
    assert tick_labels(ax) == ["greenlee"]
    assert "median is zero or undefined: zero, dead" in texts(ax)
    assert "Not ranked: zero, dead" in texts(drawn(plots._robust_cv, comparison, runs))


# Compares two runs of one ammeter; expects both plots to tell them apart by run ID.
def test_runs_of_one_ammeter_are_labelled_with_their_ids(framework):
    runs = [save(framework, values=spread(0.9)), save(framework, values=spread(0.02))]
    old, new = (run["run_id"] for run in runs)
    comparison = framework.compare(runs)
    assert tick_labels(drawn(plots._comparison_boxplot, comparison, runs)) == [old, new]
    assert tick_labels(drawn(plots._robust_cv, comparison, runs)) == [f"1. {new}", f"2. {old}"]


# Compares many runs; expects taller plots, so that the rows do not run into each other.
def test_height_grows_with_the_runs(framework, tmp_path):
    runs = [save(framework, f"ammeter{i}") for i in range(12)]
    comparison = framework.compare(runs)
    plots.draw_comparison_plots(comparison, runs, PLOT_TYPES, tmp_path)
    for name in plots.COMPARISON_PLOTS:
        with Image.open(tmp_path / f"{name}.png") as image:
            assert image.height > 1000


# Draws the ranking; expects each robust CV and its interval in place, the best at the top, and the level.
def test_robust_cv(framework):
    comparison = framework.compare(save_three(framework))
    comparison["bootstrap"]["confidence_level"] = 0.9
    ax = drawn(plots._robust_cv, comparison, [])
    assert tick_labels(ax) == ["1. entes", "2. circutor", "3. greenlee"]
    bottom, top = ax.get_ylim()
    assert bottom > top   # position 0, the best, is at the top
    lines = ax.get_lines()
    for position, run in enumerate(comparison["ranking"]):
        interval, point = lines[2 * position], lines[2 * position + 1]
        assert list(interval.get_xdata()) == run["interval"]
        assert list(interval.get_ydata()) == [position] * 2
        assert (point.get_xdata()[0], point.get_ydata()[0]) == (run["robust_cv"], position)
        assert ax.texts[position].get_text() == f"{run['robust_cv']:.3g}"
    assert "90%" in ax.get_title()
    assert ax.get_xlim()[0] == 0


# Compares a run without an interval, and then only runs that cannot be ranked; expects the plots to say so.
def test_robust_cv_without_figures(framework, tmp_path, caplog):
    runs = [save(framework, "greenlee", (0.0, 0.0, 1.0, 1.0)), save(framework, "entes")]
    ax = drawn(plots._robust_cv, framework.compare(runs), runs)
    assert texts(ax).count("(interval undefined)") == 1
    assert len(ax.get_lines()) == 3   # two points, one interval

    failed = {0: "EmptyReplyError: x", 1: "EmptyReplyError: x"}
    runs = [save(framework, name, (1.0, 1.0), errors=failed) for name in ("greenlee", "entes")]
    comparison = framework.compare(runs)
    assert "No run has a defined robust CV" in texts(drawn(plots._robust_cv, comparison, runs))
    assert "No run has a median" in texts(drawn(plots._comparison_boxplot, comparison, runs))
    directory = tmp_path / "again"
    directory.mkdir()
    plots.draw_comparison_plots(comparison, runs, PLOT_TYPES, directory)
    assert_pngs(directory, plots.COMPARISON_PLOTS)
    assert warnings_in(caplog) == []
