"""Run reports, for the console and as Markdown (API-2, BON-2; design, section 3.9).

Both forms are built from the same sections, in the same order, for every
ammeter. They take the run's dictionary, as returned by ``run_test()`` and by
the result store, so a stored run can be reported again.
"""
import math
import textwrap
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Tuple

from src.utils.config import STATISTICAL_METRICS

# Notes on the console are wrapped to this many characters.
_CONSOLE_WIDTH = 88

ACCURACY_LIMIT = (
    "These figures show precision only: how closely repeated readings agree. The true value of "
    "the current is not known, so trueness, how close the readings are to it, cannot be "
    "assessed (ISO 5725).")

_LABELS = {
    "median": "Median",
    "std_dev": "Standard deviation",
    "min": "Minimum",
    "max": "Maximum",
}


class _Section(NamedTuple):
    heading: str
    rows: List[Tuple[str, str]]   # label, value
    note: str = ""


def run_markdown(run: Dict[str, Any], metrics: Sequence[str] = STATISTICAL_METRICS) -> str:
    """The report saved with the run, as Markdown."""
    # The status comes first: it says how far the figures can be relied on.
    lines = [f"# {_title(run)}", "", f"**Status:** {run['status']}", ""]
    for section in _sections(run, metrics):
        lines += [f"## {section.heading}", ""]
        if section.rows:
            lines += ["| | |", "|---|---|"]
            lines += [f"| {_cell(label)} | {_cell(value)} |" for label, value in section.rows]
            lines.append("")
        if section.note:
            lines += [section.note, ""]
    return "\n".join(lines[:-1]) + "\n"


def run_text(run: Dict[str, Any], metrics: Sequence[str] = STATISTICAL_METRICS) -> str:
    """The report for the console, as plain text."""
    sections = _sections(run, metrics)
    width = max(len(label) for section in sections for label, _ in section.rows)
    lines = [_title(run), "=" * len(_title(run)), f"Status: {run['status']}"]
    for section in sections:
        lines += ["", section.heading]
        lines += [f"  {label:<{width}}  {value}" for label, value in section.rows]
        if section.note:
            lines += textwrap.wrap(section.note, _CONSOLE_WIDTH, initial_indent="  ",
                                   subsequent_indent="  ")
    return "\n".join(lines) + "\n"


def _title(run: Dict[str, Any]) -> str:
    return f"Test run {run['run_id']}"


def _sections(run: Dict[str, Any], metrics: Sequence[str]) -> List[_Section]:
    """Every section of the report.

    ``metrics`` chooses the statistics shown. The mean and the consistency
    figures are always shown, because BON-2 asks for them in every report.
    """
    ammeter, sampling, timing = run["ammeter"], run["sampling"], run["timing"]
    statistics, consistency, errors = run["statistics"], run["consistency"], run["errors"]
    reasons = run["undefined_reasons"]
    taken = statistics["n"] + errors["failed_samples"]

    def figure(group: Dict[str, Any], name: str, unit: str = "") -> str:
        return _figure(group[name], unit, reasons.get(name))

    return [
        _Section("Ammeter", [
            ("Name", ammeter["name"]),
            ("Type", ammeter["type"]),
            ("Method", ammeter["method"]),
            ("Address", f"{ammeter['host']}:{ammeter['port']}"),
            # A command may end with a line break; show it as "\n".
            ("Command", ammeter["command"].replace("\r", "\\r").replace("\n", "\\n")),
        ]),
        _Section("Sampling settings", [
            ("Samples", str(sampling["count"])),
            ("Duration", _figure(sampling["duration_s"], " s", digits=6)),
            ("Frequency", _figure(sampling["frequency_hz"], " Hz", digits=6)),
            ("Request timeout", f"{sampling['request_timeout_s']:.4g} s"),
        ]),
        _Section("Statistics", [
            ("Successful readings", str(statistics["n"])),
            ("Mean ± standard uncertainty",
             _mean(statistics["mean"], consistency["sem"], reasons)),
            *((label, figure(statistics, name, " A"))
              for name, label in _LABELS.items() if name in metrics),
        ]),
        _Section("Consistency", [
            ("Robust CV", figure(consistency, "robust_cv")),
            ("CV", figure(consistency, "cv")),
            ("Median absolute deviation", figure(consistency, "mad", " A")),
        ], "CV: coefficient of variation, the spread relative to the size of the readings. "
           "Lower is more consistent. The robust CV is little affected by a few extreme readings."),
        _Section("Timing", [
            ("Started", run["started_at"]),
            ("Finished", run["finished_at"]),
            ("Duration", _figure(timing["duration_s"], " s", digits=6)),
            ("Achieved frequency", _figure(timing["achieved_frequency_hz"], " Hz")),
            ("Mean lateness", _figure(_ms(timing["mean_lateness_s"]), " ms")),
            ("Maximum lateness", _figure(_ms(timing["max_lateness_s"]), " ms")),
        ]),
        _Section("Errors", [
            ("Samples taken", f"{taken} of {sampling['count']}"),
            ("Failed readings", str(errors["failed_samples"])),
            *((kind, f"{count} (first: {_first_error(run, kind)})")
              for kind, count in errors["by_type"].items()),
        ]),
        _Section("Accuracy limit", [], ACCURACY_LIMIT),
    ]


def _figure(value: Optional[float], unit: str, reason: Optional[str] = None,
            digits: int = 4) -> str:
    """A number to ``digits`` significant digits, or why there is none."""
    if value is None:
        return f"undefined ({reason})" if reason else "undefined"
    return f"{value:.{digits}g}{unit}"


def _mean(mean: Optional[float], uncertainty: Optional[float], reasons: Dict[str, str]) -> str:
    """The mean with its standard uncertainty, as section 9.1 of the specification requires."""
    if mean is None:
        return _figure(None, "", reasons.get("mean"))
    if uncertainty is None:
        return f"{mean:.4g} A; uncertainty {_figure(None, '', reasons.get('sem'))}"
    if uncertainty == 0 or not 1e-6 <= uncertainty < 1e6:
        return f"{mean:.6g} ± {uncertainty:.3g} A"
    # Three significant digits of the uncertainty, and the mean to the same
    # decimal place: more digits of the mean would say nothing.
    decimals = max(0, 2 - math.floor(math.log10(uncertainty)))
    return f"{mean:.{decimals}f} ± {uncertainty:.{decimals}f} A"


def _ms(seconds: Optional[float]) -> Optional[float]:
    return None if seconds is None else seconds * 1000


def _first_error(run: Dict[str, Any], kind: str) -> str:
    """The message of the first error of this type, without the type's name."""
    prefix = f"{kind}: "
    for error in run["readings"]["error"]:
        if error is not None and error.startswith(prefix):
            return error[len(prefix):]
    return "no message"


def _cell(text: str) -> str:
    """Text for one cell of a Markdown table: "|" or a new line would break the table."""
    return " ".join(text.replace("|", "\\|").split())
