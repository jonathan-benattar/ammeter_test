"""Run reports (API-2, BON-2): the figures shown, undefined figures and awkward text."""
import re

import pytest

from src.reporting.text import _LABELS, ACCURACY_LIMIT, run_markdown, run_text
from src.utils.config import STATISTICAL_METRICS
from test_store import AWKWARD_ERROR, make_run


def report_run(**kwargs) -> dict:
    return {**make_run(**kwargs).to_dict(), "run_id": "20261217T101500Z-greenlee-3fa9c1"}


def row(markdown: str, label: str) -> str:
    """The value next to ``label`` in a Markdown report."""
    [value] = re.findall(rf"^\| {re.escape(label)} \| (.*) \|$", markdown, re.MULTILINE)
    return value


# Reports the known data set (test plan, section 2); expects each figure under its own label.
def test_figures():
    report = run_markdown(report_run(values=(1.0, 2.0, 3.0, 4.0, 100.0)))
    expected = {
        "Successful readings": "5",
        "Mean ± standard uncertainty": "22.0 ± 19.5 A",
        "Median": "3 A",
        "Standard deviation": "43.62 A",
        "Minimum": "1 A",
        "Maximum": "100 A",
        "Robust CV": "0.4942",
        "CV": "1.983",
        "Median absolute deviation": "1 A",
        "Mean lateness": "0.03333 ms",
        "Duration": "0.5 s",
        "Samples taken": "5 of 5",
    }
    for label, value in expected.items():
        if label == "Duration":   # in both the settings and the timing
            assert report.count("| Duration | 0.5 s |") == 2
        else:
            assert row(report, label) == value
    assert ACCURACY_LIMIT in report


# Prints the console form; expects the same labels and values as in the Markdown form.
def test_console_and_markdown_say_the_same():
    run = report_run(errors={1: AWKWARD_ERROR})
    markdown, text = run_markdown(run), " ".join(run_text(run).split())
    rows = re.findall(r"^\| (\S.*?) \| (.*) \|$", markdown, re.MULTILINE)
    assert len(rows) > 20
    for label, value in rows:
        assert f"{label} {value}" in text
    for heading in re.findall(r"^## (.*)", markdown, re.MULTILINE):
        assert heading in text


# Reports runs with and without failed readings; expects the status between the title and the first section.
@pytest.mark.parametrize("errors, status", [({}, "completed"), ({1: "EmptyReplyError: x"}, "completed_with_errors")])
def test_status_comes_first(errors, status):
    run = report_run(errors=errors)
    assert run_markdown(run).split("## ")[0].endswith(f"\n\n**Status:** {status}\n\n")
    assert run_text(run).splitlines()[2:5] == [f"Status: {status}", "", "Ammeter"]


# Lists the statistics the configuration accepts; expects a label for each, or it would be left out silently.
def test_every_statistic_has_a_label():
    assert {"mean", *_LABELS} == set(STATISTICAL_METRICS)


# Chooses only the median; expects the other statistics left out, but never the mean and the CVs (BON-2).
def test_statistical_metrics_choose_the_statistics():
    report = run_markdown(report_run(), ["median"])
    assert "| Median |" in report
    for label in ("Standard deviation", "Minimum", "Maximum"):
        assert f"| {label} |" not in report
    for label in ("Mean ± standard uncertainty", "Robust CV", "CV"):
        assert row(report, label)


# Reports a run of more than three hours; expects its length in full, not as 1.234e+04.
def test_long_duration_is_shown_in_full():
    run = report_run()
    run["sampling"] = {**run["sampling"], "duration_s": 12345.0}
    run["timing"] = {**run["timing"], "duration_s": 12345.01}
    assert run_markdown(run).count("| Duration | 12345 s |") == 2


# Shows means of very different sizes; expects the mean rounded to the same place as its uncertainty.
@pytest.mark.parametrize("values, expected", [
    ((0.5, 0.7), "0.600 ± 0.100 A"),
    ((1000.0, 3000.0), "2000 ± 1000 A"),
    ((0.00031, 0.00033), "0.0003200 ± 0.0000100 A"),
    ((2.0, 2.0), "2 ± 0 A"),
    ((1e-12, 3e-12), "2e-12 ± 1e-12 A"),
    ((1e9, 3e9), "2e+09 ± 1e+09 A"),
])
def test_mean_is_rounded_like_its_uncertainty(values, expected):
    assert row(run_markdown(report_run(values=values)), "Mean ± standard uncertainty") == expected


# Reports runs with one reading, with none, and with a median of zero; expects each reason in the report.
def test_undefined_figures_give_the_reason():
    one = run_markdown(report_run(values=(0.5, 0.1), errors={1: "EmptyReplyError: x"}))
    assert row(one, "Mean ± standard uncertainty") == (
        "0.5 A; uncertainty undefined (at least two successful readings are needed)")
    none = run_markdown(report_run(values=(0.5,), errors={0: "EmptyReplyError: x"}))
    assert row(none, "Mean ± standard uncertainty") == "undefined (there are no successful readings)"
    zero = run_markdown(report_run(values=(-1.0, 0.0, 2.0)))
    assert row(zero, "Robust CV") == "undefined (the median is zero)"


# Reports a timing figure stored as null; expects "undefined" instead of a failure.
def test_undefined_timing():
    run = report_run()
    run["timing"] = dict.fromkeys(run["timing"])
    report = run_markdown(run)
    assert row(report, "Mean lateness") == row(report, "Achieved frequency") == "undefined"


# Reports a run stopped after 2 of 5 samples, one of them failed; expects both numbers.
def test_samples_taken_include_failed_ones():
    run = report_run(values=(1.0, 2.0), errors={1: "EmptyReplyError: x"})
    run["sampling"] = {**run["sampling"], "count": 5}
    assert row(run_markdown(run), "Samples taken") == "2 of 5"


# Reports a command that ends with a line break; expects it shown as an escape code in both forms.
def test_command_with_a_line_break():
    run = report_run()
    run["ammeter"] = {**run["ammeter"], "command": "MEASURE?\r\n"}
    assert row(run_markdown(run), "Command") == r"MEASURE?\r\n"
    assert re.search(r"^  Command +MEASURE\?\\r\\n$", run_text(run), re.MULTILINE)


# Prints the console form; expects the notes complete, and no line longer than 90 characters.
def test_console_notes_are_wrapped():
    text = run_text(report_run())
    assert max(map(len, text.splitlines())) <= 90
    assert ACCURACY_LIMIT in " ".join(text.split())


# Puts "|" and new lines in the method and in an error; expects one table row for each, with "|" escaped.
def test_awkward_text_does_not_break_the_table():
    run = report_run(errors={0: "InvalidReplyError: a|b\nc", 2: "InvalidReplyError: later"})
    run["ammeter"] = {**run["ammeter"], "method": "Ohm|s\nlaw"}
    report = run_markdown(run)
    assert row(report, "Method") == r"Ohm\|s law"
    assert row(report, "InvalidReplyError") == r"2 (first: a\|b c)"
