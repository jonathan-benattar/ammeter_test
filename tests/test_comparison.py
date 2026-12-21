"""Comparing runs: T-BON-3, the comparison part of T-RES-4, and the report of T-BON-5.

test_reliability.py checks the ranking itself.
"""
import dataclasses
import json
import re
import socket
from datetime import timedelta

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

import src.__main__ as cli
from conftest import COMMANDS, framework_config, free_ports
from src.analysis.reliability import robust_cv_interval
from src.errors import ConfigError, ResultStoreError
from src.reporting import text as text_module
from src.reporting.text import (
    ACCURACY_LIMIT, EMULATOR_LIMIT, comparison_markdown, comparison_text)
from src.results import store as store_module
from src.results.models import Comparison
from src.testing.test_framework import AmmeterTestFramework
from test_cli import run_cli
from test_reliability import spread
from test_store import START, make_run

METHODS = {"greenlee": "Ohm's law", "entes": "Hall effect", "circutor": "Rogowski coil integration"}


@pytest.fixture
def framework(in_tmp_path):
    config = framework_config(in_tmp_path, analysis={"reliability": {"seed": 7}})
    with AmmeterTestFramework(str(config)) as framework:
        yield framework


def save(framework, name="greenlee", values=spread(0.2), **kwargs) -> dict:
    """Save a made-up run and return it as run_test() would."""
    run = make_run(name=name, values=values, **kwargs)
    spec = dataclasses.replace(run.ammeter, method=METHODS.get(name, name))
    return framework.store.save(dataclasses.replace(run, ammeter=spec)).to_dict()


def save_three(framework) -> list:
    """Runs of the three ammeters, of which entes is clearly the most precise."""
    return [save(framework, "greenlee", spread(0.9, centre=0.3)),
            save(framework, "entes", spread(0.02, centre=70)),
            save(framework, "circutor", spread(0.2, centre=0.03))]


def without_identity(comparison: dict) -> dict:
    """The comparison without what differs each time: its ID and time, and the table, which needs its own check."""
    return {k: v for k, v in comparison.items() if k not in ("comparison_id", "created_at", "table")}


def verdict(comparison) -> str:
    [line] = re.findall(r"^\*\*Verdict:\*\* (.*)$", comparison_markdown(comparison), re.MULTILINE)
    return line


def section(markdown: str, heading: str) -> list:
    """The rows of the table under ``heading``, as lists of cells; the first is the header."""
    [body] = re.findall(rf"^## {heading}\n\n(.*?)(?=^## |\Z)", markdown, re.MULTILINE | re.DOTALL)
    rows = [re.split(r"(?<!\\) ?\| ?", line)[1:-1] for line in body.splitlines() if line.startswith("|")]
    return [rows[0], *rows[2:]]


# ----------------------------------------------------------------- T-RES-4 ---

# Compares runs in memory, by ID, and mixed; expects the same result each time.
def test_stored_and_fresh_runs_compare_the_same(framework):
    runs = save_three(framework)
    ids = [run["run_id"] for run in runs]
    fresh = framework.compare(runs)
    for given in (ids, [ids[0], *runs[1:]]):
        stored = framework.compare(given)
        assert without_identity(stored) == without_identity(fresh)
        assert_frame_equal(stored["table"], fresh["table"], check_exact=True)
        assert stored["comparison_id"] != fresh["comparison_id"]
    assert fresh["run_ids"] == ids


# Compares two runs of one ammeter, the later one more precise; expects it to win, named by its run ID.
def test_two_runs_of_one_ammeter(framework):
    old = save(framework, values=spread(0.9))
    new = save(framework, values=spread(0.02), start=START + timedelta(days=7))
    comparison = framework.compare([old["run_id"], new["run_id"]])
    assert comparison["winner"] == {"run_id": new["run_id"], "name": "greenlee", "method": "Ohm's law"}
    text = verdict(comparison)
    assert text.startswith(f"greenlee (run {new['run_id']}) is the most reliable")
    assert old["run_id"] in text
    # The names are equal, so the figures are labelled with the run IDs.
    rows = section(comparison_markdown(comparison), "Measurements")
    assert [row[0] for row in rows[1:]] == [old["run_id"], new["run_id"]]


# Compares runs with equal and with different sampling settings; expects a note only for the second.
@pytest.mark.parametrize("changed, noted", [
    ({}, False), ({"count": 61}, True), ({"duration_s": 6.1}, True), ({"frequency_hz": 9.9}, True),
])
def test_different_sampling_settings_are_noted(framework, changed, noted):
    first = save(framework)
    run = make_run(name="entes", values=spread(0.2))
    sampling = dataclasses.replace(run.ammeter.sampling, **changed)
    second = framework.store.save(dataclasses.replace(
        run, ammeter=dataclasses.replace(run.ammeter, sampling=sampling)))
    report = comparison_markdown(framework.compare([first, second.run_id]))
    assert ("different sampling settings" in report) == noted


# Gives too few runs, the same run twice, and an unknown one; expects an error that says so, and nothing saved.
def test_runs_that_cannot_be_compared(framework):
    run = save(framework)
    unknown = "20261217T101500Z-greenlee-000000"
    for given, error, message in [
        ([], ConfigError, "at least two runs, got 0"),
        ([run], ConfigError, "at least two runs, got 1"),
        ([run, run["run_id"]], ConfigError, f"with itself: {run['run_id']}"),
        ([run, unknown], ResultStoreError, unknown),
    ]:
        with pytest.raises(error, match=message):
            framework.compare(given)
    assert not framework.store.comparisons_dir.exists()


# --------------------------------------------------------- the saved comparison ---

# Reads the saved files; expects what compare() returned, with the settings needed to repeat it.
def test_saved_files(framework):
    comparison = framework.compare(save_three(framework))
    assert re.fullmatch(r"\d{8}T\d{6}Z-compare-[0-9a-f]{6}", comparison["comparison_id"])
    directory = framework.store.comparisons_dir / comparison["comparison_id"]
    assert {path.name for path in directory.iterdir()} == {"comparison.json", "comparison.csv", "report.md"}

    saved = json.loads((directory / "comparison.json").read_text(encoding="utf-8"))
    assert saved == {k: v for k, v in comparison.items() if k != "table"}
    assert saved["bootstrap"] == {"method": "percentile", "resamples": 2000, "confidence_level": 0.95,
                                  "seed": 7}
    assert saved["winner"]["name"] == "entes" and saved["outcome"] == "clear_winner"

    table = pd.read_csv(directory / "comparison.csv")
    assert list(table["name"]) == list(COMMANDS)
    assert list(table["rank"]) == [3, 1, 2]
    assert list(table["run_id"]) == comparison["run_ids"]
    best = saved["ranking"][0]
    assert table.loc[1, ["robust_cv_low", "robust_cv_high"]].tolist() == pytest.approx(best["interval"])
    assert (directory / "report.md").read_text(encoding="utf-8") == comparison_markdown(comparison)


# Sets no seed; expects a different one each time, and the same result when it is then set.
def test_missing_seed_is_chosen_and_stored(framework):
    runs = save_three(framework)
    settings = dataclasses.replace(framework.settings.analysis.reliability, seed=None)
    first, second = (Comparison.from_runs(runs, settings).metadata() for _ in range(2))
    assert first["bootstrap"]["seed"] != second["bootstrap"]["seed"]
    repeated = Comparison.from_runs(
        runs, dataclasses.replace(settings, seed=first["bootstrap"]["seed"])).metadata()
    assert without_identity(repeated) == without_identity(first)


# Compares runs without a single figure; expects empty cells in the table, null in the file, and both reports.
def test_runs_without_figures(framework):
    failed = {0: "EmptyReplyError: x", 1: "EmptyReplyError: x"}
    runs = [save(framework, name, (1.0, 1.0), errors=failed) for name in ("greenlee", "entes")]
    comparison = framework.compare(runs)
    assert (comparison["outcome"], comparison["ranking"], comparison["winner"]) == ("no_ranking", [], None)
    assert comparison["table"][["mean", "robust_cv", "robust_cv_low", "rank"]].isna().all(axis=None)
    assert str(comparison["table"]["mean"].dtype) == "float64"
    assert str(comparison["table"]["rank"].dtype) == "Int64"
    for report in (comparison_markdown(comparison), comparison_text(comparison)):
        assert "No ranking is possible" in report and "there are none" in report
        assert report.count("there are no successful readings") == 2
        assert not re.search(r"\bnan\b|<NA>|None", report)


# Makes the table fail to save; expects an error, nothing left behind, and the runs untouched.
def test_failed_save_leaves_nothing_behind(framework, monkeypatch):
    runs = save_three(framework)

    def fail(path, table):
        raise OSError("disk full")

    monkeypatch.setattr(store_module, "_write_csv", fail)
    with pytest.raises(ResultStoreError, match="cannot save the comparison.*disk full"):
        framework.compare(runs)
    assert list(framework.store.comparisons_dir.iterdir()) == []
    assert len(framework.store.list()) == 3


# Makes the report fail; expects the comparison saved without it, and a warning naming it.
def test_failed_report_does_not_lose_the_comparison(framework, monkeypatch, caplog):
    runs = save_three(framework)
    monkeypatch.setattr(text_module, "_verdict", lambda comparison: 1 / 0)
    comparison = framework.compare(runs)
    directory = framework.store.comparisons_dir / comparison["comparison_id"]
    assert {path.name for path in directory.iterdir()} == {"comparison.json", "comparison.csv"}
    assert f"the report of comparison {comparison['comparison_id']} could not be made" in caplog.text


# Edits a run's file by hand: an unknown entry, and a reason that is not text; expects a comparison all the same.
def test_run_edited_by_hand(framework):
    good, edited = save(framework, "entes"), save(framework, values=(-1.0, 0.0, 2.0))
    path = framework.store.runs_dir / edited["run_id"] / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["undefined_reasons"]["robust_cv"] = 5
    data["statistics"]["note"] = "checked by hand"
    path.write_text(json.dumps(data), encoding="utf-8")
    comparison = framework.compare([edited["run_id"], good["run_id"]])
    assert "note" not in comparison["table"]
    assert "Not ranked" in comparison_text(comparison)


# ----------------------------------------------------------------- the report ---

# Reports three separated runs; expects each figure in its place, the winner's method, and both limits.
def test_report(framework):
    runs = save_three(framework)
    comparison = framework.compare(runs)
    report = comparison_markdown(comparison)
    assert verdict(comparison) == (
        "entes is the most reliable (measurement method: Hall effect). It has the lowest robust CV, and its "
        "95% confidence interval does not overlap that of the next, circutor.")
    assert re.findall(r"^## (.*)", report, re.MULTILINE) == [
        "Runs", "Measurements", "Ranking", "Accuracy and emulator limits"]

    _, *rows = section(report, "Runs")
    assert [row[0] for row in rows] == list(COMMANDS)
    assert rows[0] == ["greenlee", "greenlee", "completed", "60 of 60", "6 s at 10 Hz", runs[0]["run_id"]]

    header, *rows = section(report, "Measurements")
    for run, row in zip(runs, rows):
        cells = dict(zip(header, row))
        statistics, consistency = run["statistics"], run["consistency"]
        assert re.fullmatch(r"-?[\d.]+ ± [\d.]+ A", cells["Mean ± standard uncertainty"])
        assert float(cells["Mean ± standard uncertainty"].split()[0]) == pytest.approx(statistics["mean"], rel=0.01)
        for label, value in [("Median", statistics["median"]), ("Standard deviation", statistics["std_dev"]),
                             ("Minimum", statistics["min"]), ("Maximum", statistics["max"])]:
            assert cells[label] == f"{value:.4g} A"
        assert (cells["Robust CV"], cells["CV"]) == (f"{consistency['robust_cv']:.4g}", f"{consistency['cv']:.4g}")

    header, *rows = section(report, "Ranking")
    assert header[4] == "95% interval"
    assert [row[:3] for row in rows] == [["1", "entes", "Hall effect"], ["2", "circutor", "Rogowski coil integration"],
                                         ["3", "greenlee", "Ohm's law"]]
    for ranked, row in zip(comparison["ranking"], rows):
        low, high = ranked["interval"]
        assert row[3:] == [f"{ranked['robust_cv']:.4g}", f"{low:.4g} to {high:.4g}", ranked["run_id"]]
    assert "2000 resamples, seed 7." in report
    assert ACCURACY_LIMIT in report and EMULATOR_LIMIT in report


# Prints the console form, with a run that is not ranked; expects every cell and note of the Markdown form.
def test_console_and_markdown_say_the_same(framework):
    comparison = framework.compare([*save_three(framework), save(framework, "dead", (-1.0, 0.0, 2.0))])
    markdown, text = comparison_markdown(comparison), " ".join(comparison_text(comparison).split())
    for heading in ("Runs", "Measurements", "Ranking", "Not ranked"):
        assert heading in text
        for row in section(markdown, heading):
            assert " ".join(row) in text
    assert verdict(comparison) in text
    assert ACCURACY_LIMIT in text and EMULATOR_LIMIT in text
    assert section(markdown, "Not ranked")[1][:3] == ["dead", "dead", "the median is zero"]


# Compares equal runs, and runs of which the first or second has no interval; expects no clear winner, and the
# right reason.
@pytest.mark.parametrize("first, second, reason", [
    (spread(0.2), spread(0.2), "greenlee and entes, overlap."),
    ((0.0, 0.0, 1.0, 1.0), spread(3), "greenlee and entes, could not both be calculated."),
    (spread(0.2), (0.0, 0.0, 1.0, 1.0), "greenlee and entes, could not both be calculated."),
])
def test_no_clear_winner_gives_the_reason(framework, first, second, reason):
    comparison = framework.compare([save(framework, "greenlee", first), save(framework, "entes", second)])
    assert comparison["winner"] is None
    assert verdict(comparison).startswith("No clear winner: the 95% confidence intervals of the top two, ")
    assert verdict(comparison).endswith(reason)
    assert ("undefined (too many" in comparison_text(comparison)) == ("calculated" in reason)


# Chooses only the median; expects the other statistics left out, but never the mean and the CVs.
def test_statistical_metrics_choose_the_statistics(framework):
    [header, *_] = section(comparison_markdown(framework.compare(save_three(framework)), ["median"]), "Measurements")
    assert header == ["Ammeter", "Mean ± standard uncertainty", "Median", "Robust CV", "CV"]


# Sets the statistics, resamples and level in the configuration; expects compare() and the command to use them.
def test_settings_are_used(framework, tmp_path, capsys):
    ids = [run["run_id"] for run in save_three(framework)]
    config = str(framework_config(tmp_path, analysis={
        "statistical_metrics": ["median"],
        "reliability": {"bootstrap_resamples": 150, "confidence_level": 0.8, "seed": 3}}))
    assert cli.main(["compare", *ids, "--config", config]) == 0
    [directory] = framework.store.comparisons_dir.iterdir()
    for report in (capsys.readouterr().out, (directory / "report.md").read_text(encoding="utf-8")):
        assert "Median" in report and "Maximum" not in report
    best = json.loads((directory / "comparison.json").read_text(encoding="utf-8"))["ranking"][0]
    assert tuple(best["interval"]) == robust_cv_interval(spread(0.02, centre=70), 150, 0.8, seed=3)


# Uses levels that floating-point arithmetic or rounding would show wrongly; expects each in full.
@pytest.mark.parametrize("level, shown", [(0.07, "7%"), (0.9, "90%"), (0.9999999, "99.99999%")])
def test_confidence_level_is_shown_in_full(framework, level, shown):
    comparison = framework.compare(save_three(framework))
    comparison["bootstrap"]["confidence_level"] = level
    assert f"its {shown} confidence interval" in verdict(comparison)
    assert section(comparison_markdown(comparison), "Ranking")[0][4] == f"{shown} interval"


# Puts "|" and a new line in the winner's method; expects the verdict and each row to stay on one line.
def test_awkward_text_does_not_break_the_report(framework):
    runs = save_three(framework)
    runs[1]["ammeter"]["method"] = "Hall|\neffect"
    comparison = framework.compare(runs)
    assert "(measurement method: Hall| effect)" in verdict(comparison)
    assert section(comparison_markdown(comparison), "Ranking")[1][2] == r"Hall\| effect"
    assert "Hall| effect" in comparison_text(comparison)


# ----------------------------------------------------------------- T-BON-3 ---

# Compares fresh runs of all three ammeters at a 90% level; expects one saved report with all of them, and
# the same report from their IDs.
def test_compare_command(tmp_path):
    config = framework_config(tmp_path, analysis={"reliability": {"confidence_level": 0.9, "seed": 3}})
    result = run_cli("compare", "--config", config, cwd=tmp_path, PYTHONIOENCODING="cp1252")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    [directory] = (tmp_path / "results" / "comparisons").iterdir()
    assert str(directory) in result.stdout
    report = (directory / "report.md").read_text(encoding="utf-8")
    assert [row[0] for row in section(report, "Runs")[1:]] == list(COMMANDS)
    assert {row[2] for row in section(report, "Ranking")[1:]} == set(METHODS.values())
    assert "90% interval" in report and "95%" not in report
    assert "**Verdict:** " in report
    assert ACCURACY_LIMIT in report and EMULATOR_LIMIT in report

    run_ids = json.loads((directory / "comparison.json").read_text(encoding="utf-8"))["run_ids"]
    again = run_cli("compare", *run_ids, "--config", config, cwd=tmp_path)
    assert again.returncode == 0, again.stderr
    assert "Testing" not in again.stdout
    body = result.stdout[result.stdout.index("Verdict:"):].split("Saved in")[0]
    assert body in again.stdout


# Compares stored runs, one of them with failed readings, while a port is in use; expects exit code 0,
# because nothing is measured.
def test_comparing_stored_runs_needs_no_emulators(framework, tmp_path, capsys):
    runs = [save(framework), save(framework, "entes", errors={0: "EmptyReplyError: x"})]
    ports = dict(zip(COMMANDS, free_ports(3)))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("localhost", ports["greenlee"]))
        other_program.listen()
        config = str(framework_config(tmp_path, ports))
        assert cli.main(["compare", *(run["run_id"] for run in runs), "--config", config]) == 0
    output = capsys.readouterr().out
    assert "completed_with_errors" in output and "59 of 60" in output


# Compares stored runs with sampling settings that need rounding; expects no warning, because no samples are taken.
def test_comparing_stored_runs_gives_no_sampling_warning(framework, tmp_path, caplog):
    ids = [save(framework, name)["run_id"] for name in ("greenlee", "entes")]
    config = str(framework_config(tmp_path, testing={
        "sampling": {"total_duration_seconds": 0.05, "sampling_frequency_hz": 50}}))
    assert cli.main(["compare", *ids, "--config", config]) == 0
    assert caplog.text == ""


# Compares fresh runs of which one gets no reply; expects it listed but not ranked, and exit code 1.
def test_failed_readings_exit_with_1(tmp_path):
    config = framework_config(tmp_path, commands={"entes": "MEASURE_ENTES"})
    result = run_cli("compare", "--config", config, cwd=tmp_path)
    assert result.returncode == 1, result.stderr
    assert re.search(r"^Not ranked\n.*\n +entes +Hall effect +there are no successful readings",
                     result.stdout, re.MULTILINE)
    assert "Traceback" not in result.stderr


# Gives one run ID, an unknown one, and a configuration with one ammeter; expects the right exit code, and
# nothing measured.
def test_compare_command_errors(framework, tmp_path, capsys, monkeypatch):
    run_id = save(framework)["run_id"]
    monkeypatch.setattr(AmmeterTestFramework, "run_test", lambda self, name: pytest.fail("measured"))
    config = str(framework_config(tmp_path))
    assert cli.main(["compare", run_id, "--config", config]) == 2
    assert "at least two runs, got 1" in capsys.readouterr().err
    assert cli.main(["compare", run_id, "../runs", "--config", config]) == 1
    assert "../runs" in capsys.readouterr().err
    one = str(framework_config(tmp_path, {"greenlee": free_ports(1)[0]}))
    assert cli.main(["compare", "--config", one]) == 2
    assert "only greenlee" in capsys.readouterr().err
