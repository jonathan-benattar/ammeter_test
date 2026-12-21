"""Saving, loading and listing runs, and saving comparisons (RES-1 to RES-3).

See section 3.8 of the design.

Each run is a directory, ``<results_dir>/runs/<run_id>/``, holding
``run.json`` (metadata and figures), ``readings.csv`` (one row per sample) and,
when the framework saves it, ``report.md`` (the report) and ``plots/``. A comparison is saved
in the same way, as ``<results_dir>/comparisons/<comparison_id>/``.

Saving is all or nothing (D5): a run or comparison is written to a temporary
directory, which is then renamed. A save that fails leaves nothing behind and never
touches earlier runs.
"""
import dataclasses
import io
import json
import logging
import math
import os
import re
import secrets
import shutil
import tempfile
from contextlib import contextmanager
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Generator, Optional, Tuple, Union

import pandas as pd

from src.errors import ResultStoreError
from src.results.models import (
    COUNT, FIGURE, MAPPING, NUMBER, READINGS_DTYPES, RUN_FORMAT, SAMPLES_FILE, SCHEMA_VERSION,
    TABLE_FILE, TEXT, TIME, Comparison, TestRun, readings_frame)

_log = logging.getLogger(__name__)

RUN_FILE = "run.json"
COMPARISON_FILE = "comparison.json"
REPORT_FILE = "report.md"
PLOTS_DIR = "plots"
_TMP_PREFIX = ".tmp-"

# UTC start time, ammeter name, random hex digits (D4). An ID must match this
# before it is used in a path, so an ID such as "../x" cannot read files
# outside the runs directory.
_RUN_ID_PATTERN = re.compile(r"\d{8}T\d{6}Z-[A-Za-z0-9_-]+-[0-9a-f]{6}")
_RANDOM_BYTES = 3   # 6 hexadecimal digits

# Takes the place of the ammeter name in a comparison's ID (D4).
_COMPARISON_NAME = "compare"

# With 16.7 million random parts for each second and ammeter, repeated
# collisions mean that something is wrong. Stop instead of looping forever.
_MAX_ID_ATTEMPTS = 100

# What reading a damaged file can raise: text that is not JSON, CSV or UTF-8,
# or a wrong value (all ValueErrors), a number too large to convert, or JSON
# nested too deep for the parser.
_DAMAGED = (ValueError, OverflowError, RecursionError)


class ResultStore:
    """The runs and comparisons saved under one results directory."""

    def __init__(self, results_dir: Union[str, Path]):
        self.runs_dir = Path(results_dir) / "runs"
        self.comparisons_dir = Path(results_dir) / "comparisons"

    # --- saving (RES-1, RES-2) ----------------------------------------------

    def check_usable(self) -> None:
        """Raise ``ResultStoreError`` if no run can be saved here.

        Called before measuring, so that the readings of a long run are not
        lost because of a wrong or protected directory.
        """
        try:
            self.runs_dir.mkdir(parents=True, exist_ok=True)
            os.rmdir(tempfile.mkdtemp(prefix=_TMP_PREFIX, dir=self.runs_dir))
        except OSError as err:
            raise ResultStoreError(f"cannot save runs in {self.runs_dir}: {err}") from err

    def save(self, run: TestRun,
             report: Optional[Callable[[Dict[str, Any]], str]] = None,
             plots: Optional[Callable[[Dict[str, Any], Path], None]] = None) -> TestRun:
        """Save ``run`` under a new unique ID, and return it with that ID set.

        ``report``, if given, turns the run's dictionary into the text of
        ``report.md``. It is a function, not the text, because the report
        names the run ID, which is chosen here. If the report cannot be
        made, the run is saved without it, with a warning: the readings cannot
        be taken again, but a report can be made from them at any time.
        ``plots``, if given, draws the run's plots in the directory it is
        given, and is treated in the same way.

        Raises ``ResultStoreError`` if it cannot be saved; nothing is left
        behind, and earlier runs are unchanged.
        """
        started = datetime.fromisoformat(run.started_at)
        with self._new_directory(self.runs_dir, started, run.ammeter.name,
                                 f"run of {run.ammeter.name}") as (run_id, tmp_dir):
            run = dataclasses.replace(run, run_id=run_id)
            _write_json(tmp_dir / RUN_FILE, run.metadata())
            _write_csv(tmp_dir / SAMPLES_FILE, readings_frame(run.samples))
            if report is not None:
                _write_report(tmp_dir / REPORT_FILE, f"run {run_id}",
                              lambda: report(run.to_dict()))
            if plots is not None:
                _draw_plots(tmp_dir / PLOTS_DIR, f"run {run_id}",
                            lambda directory: plots(run.to_dict(), directory))
        return run

    def save_comparison(self, comparison: Comparison,
                        report: Optional[Callable[[Dict[str, Any]], str]] = None,
                        plots: Optional[Callable[[Dict[str, Any], Path], None]] = None
                        ) -> Comparison:
        """Save ``comparison`` under a new unique ID, and return it with that ID set.

        Works like ``save()``, including what happens if the report or the plots cannot be made.
        """
        created = datetime.fromisoformat(comparison.created_at)
        with self._new_directory(self.comparisons_dir, created, _COMPARISON_NAME,
                                 "comparison") as (comparison_id, tmp_dir):
            comparison = dataclasses.replace(comparison, comparison_id=comparison_id)
            _write_json(tmp_dir / COMPARISON_FILE, comparison.metadata())
            _write_csv(tmp_dir / TABLE_FILE, comparison.table)
            if report is not None:
                _write_report(tmp_dir / REPORT_FILE, f"comparison {comparison_id}",
                              lambda: report(comparison.to_dict()))
            if plots is not None:
                _draw_plots(tmp_dir / PLOTS_DIR, f"comparison {comparison_id}",
                            lambda directory: plots(comparison.to_dict(), directory))
        return comparison

    @contextmanager
    def _new_directory(self, parent: Path, time: datetime, name: str,
                       what: str) -> Generator[Tuple[str, Path], None, None]:
        """Give the ``with`` block a new ID and a temporary directory to fill.

        When the block ends, the directory is renamed to the ID. If anything
        fails, it is deleted, and ``ResultStoreError`` names ``what`` was being
        saved.
        """
        tmp_dir: Optional[Path] = None
        try:
            parent.mkdir(parents=True, exist_ok=True)
            new_id, tmp_dir = _reserve_id(parent, time, name)
            yield new_id, tmp_dir
            # os.rename, unlike shutil.move or os.replace, refuses to replace
            # an existing run.
            os.rename(tmp_dir, parent / new_id)
        except BaseException as err:
            # BaseException, so that Ctrl+C also leaves nothing partial behind.
            if tmp_dir is not None:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            if isinstance(err, ResultStoreError) or not isinstance(err, Exception):
                raise
            raise ResultStoreError(f"cannot save the {what} in {parent}: {err}") from err

    # --- retrieval (RES-3) --------------------------------------------------

    def load(self, run_id: str) -> Dict[str, Any]:
        """Return a saved run, equal to ``TestRun.to_dict()`` of the run that was saved."""
        run = self._load_metadata(run_id)
        path = self.runs_dir / run_id / SAMPLES_FILE
        try:
            readings = _read_readings(path)
            # A file cut off between two lines still reads without an error, so
            # compare it with the counts in run.json.
            taken, good = _sample_count(run), run["statistics"]["n"]
            if (len(readings), readings["value_a"].count()) != (taken, good):
                raise ValueError(f"expected {taken} samples with {good} readings, got "
                                 f"{len(readings)} with {readings['value_a'].count()}")
            run["readings"] = readings
        except (OSError, *_DAMAGED) as err:
            raise ResultStoreError(f"cannot load run {run_id}: {path}: {err}") from err
        return run

    def list(self, name: Optional[str] = None, type: Optional[str] = None,
             since: Union[str, date, datetime, None] = None) -> pd.DataFrame:
        """Return a table of the saved runs, oldest first, one row per run.

        ``name`` and ``type`` keep only that ammeter or kind of ammeter.
        ``since`` keeps runs started at or after that date or time, which is
        taken as UTC unless it says otherwise. ``samples`` counts the samples
        taken, including failed ones.

        A run that cannot be read is skipped with a warning, so that one
        damaged run does not hide the others.
        """
        rows = []
        for run_id in self._run_ids():
            try:
                run = self._load_metadata(run_id)
                rows.append({
                    "run_id": run_id,
                    "name": run["ammeter"]["name"],
                    "type": run["ammeter"]["type"],
                    "started_at": pd.Timestamp(datetime.fromisoformat(run["started_at"])),
                    "samples": _sample_count(run),
                    "status": run["status"],
                    "mean": run["statistics"]["mean"],
                    "robust_cv": run["consistency"]["robust_cv"],
                })
            except ResultStoreError as err:
                _log.warning("skipping a run: %s", err)

        table = pd.DataFrame(rows, columns=["run_id", "name", "type", "started_at", "samples",
                                            "status", "mean", "robust_cv"])
        # Set the types explicitly, so that they are the same when the table is
        # empty or every figure in a column is undefined (null in run.json, nan
        # in the table).
        table["started_at"] = pd.to_datetime(table["started_at"], utc=True)
        table = table.astype({"samples": "int64", "mean": "float64", "robust_cv": "float64"})
        if name is not None:
            table = table[table["name"] == name]
        if type is not None:
            table = table[table["type"] == type]
        if since is not None:
            start = pd.Timestamp(since)
            start = start.tz_localize("UTC") if start.tzinfo is None else start.tz_convert("UTC")
            table = table[table["started_at"] >= start]
        return table.sort_values(["started_at", "run_id"], ignore_index=True)

    def _run_ids(self):
        """IDs of the saved runs. Anything else in the directory is ignored,
        including a temporary directory left by a process killed while saving."""
        try:
            return [entry.name for entry in self.runs_dir.iterdir()
                    if _RUN_ID_PATTERN.fullmatch(entry.name)]
        except FileNotFoundError:
            return []   # nothing has been saved yet
        except OSError as err:
            raise ResultStoreError(f"cannot list the runs in {self.runs_dir}: {err}") from err

    def _load_metadata(self, run_id: str) -> Dict[str, Any]:
        """Read and check ``run.json``."""
        if not _RUN_ID_PATTERN.fullmatch(run_id):
            raise ResultStoreError(
                f"{run_id!r} is not a run ID; expected the form 20261217T101500Z-greenlee-3fa9c1")
        run_dir = self.runs_dir / run_id
        if not run_dir.is_dir():
            raise ResultStoreError(f"run {run_id} not found in {self.runs_dir}")
        path = run_dir / RUN_FILE
        try:
            run = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, *_DAMAGED) as err:
            raise ResultStoreError(f"cannot load run {run_id}: {path}: {err}") from err
        version = run.get("schema_version") if isinstance(run, dict) else None
        if version != SCHEMA_VERSION:
            raise ResultStoreError(
                f"cannot load run {run_id}: {path}: schema_version must be {SCHEMA_VERSION}, "
                f"got {version!r}")
        try:
            _check_format(run, RUN_FORMAT)
            if run["run_id"] != run_id:
                raise ValueError(f"it holds the run {run['run_id']!r}")
        except ValueError as err:
            raise ResultStoreError(f"cannot load run {run_id}: {path} is damaged: {err}") from err
        return run


def _reserve_id(parent: Path, time: datetime, name: str) -> Tuple[str, Path]:
    """Choose an unused ID; return it with its new, empty temporary directory in ``parent``.

    Creating the temporary directory reserves the ID: ``mkdir`` fails if
    it exists, so two processes cannot both hold the same ID. The check for
    a finished run comes after it, because only the holder of the
    temporary directory can create that run.
    """
    prefix = f"{time.astimezone(timezone.utc):%Y%m%dT%H%M%SZ}-{name}"
    for _ in range(_MAX_ID_ATTEMPTS):
        new_id = f"{prefix}-{secrets.token_hex(_RANDOM_BYTES)}"
        tmp_dir = parent / f"{_TMP_PREFIX}{new_id}"
        try:
            tmp_dir.mkdir()
        except FileExistsError:
            continue
        if not (parent / new_id).exists():
            return new_id, tmp_dir
        tmp_dir.rmdir()
    raise ResultStoreError(
        f"cannot find an unused ID for {prefix} in {parent} "
        f"after {_MAX_ID_ATTEMPTS} attempts")


def _check_format(value: Any, expected: Union[str, Dict[str, Any]], where: str = "") -> None:
    """Raise ``ValueError``, naming the entry, if ``value`` does not fit ``expected``.

    ``expected`` is ``RUN_FORMAT`` or a part of it. Entries it does not know
    are ignored.
    """
    if isinstance(expected, dict):
        if not isinstance(value, dict):
            raise ValueError(f"{where}: expected a mapping, got {value!r:.40}")
        for key, part in expected.items():
            entry = f"{where}.{key}" if where else key
            if key not in value:
                raise ValueError(f"{entry}: is missing")
            _check_format(value[key], part, entry)
    elif not _FITS[expected](value):
        raise ValueError(f"{where}: expected {expected}, got {value!r:.40}")


def _is_count(value: Any) -> bool:
    # type(), because True is an int too. The upper limit keeps the sum of two
    # counts within the list table's int64 column.
    return type(value) is int and 0 <= value < 2 ** 62


def _is_number(value: Any) -> bool:
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:   # a whole number too large for a float
        return False


def _is_time(value: Any) -> bool:
    try:
        datetime.fromisoformat(value)
    except (TypeError, ValueError):   # not text, or not a time
        return False
    return True


_FITS = {
    TEXT: lambda value: isinstance(value, str),
    TIME: _is_time,
    COUNT: _is_count,
    NUMBER: _is_number,
    FIGURE: lambda value: value is None or _is_number(value),
    MAPPING: lambda value: isinstance(value, dict),
}


def _sample_count(run: Dict[str, Any]) -> int:
    """Number of samples taken, including failed ones."""
    return run["statistics"]["n"] + run["errors"]["failed_samples"]


def _write_json(path: Path, data: Dict[str, Any]) -> None:
    # newline="\n" gives the same file on every system. allow_nan=False,
    # because nan and inf are not valid JSON and other programs reject them.
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=2, ensure_ascii=False, allow_nan=False)
        f.write("\n")


def _write_report(path: Path, what: str, make_report: Callable[[], str]) -> None:
    """Write the report, or warn that ``what`` is saved without one."""
    try:
        path.write_bytes(make_report().encode("utf-8"))
    except Exception as err:   # whatever it is, it must not cost the results
        path.unlink(missing_ok=True)   # it may be incomplete
        _log.warning("the report of %s could not be made, so it is saved without one: %s: %s",
                     what, type(err).__name__, err)


def _draw_plots(directory: Path, what: str, draw_function: Callable[[Path], None]) -> None:
    """Let ``draw_function`` fill ``directory``, or warn that plots of ``what`` are missing.

    ``draw_function`` deals with a single plot that fails. This is for anything else,
    such as a plotting library that cannot be loaded.
    """
    try:
        directory.mkdir()
        draw_function(directory)
        if not any(directory.iterdir()):   # none was chosen, or none could be drawn
            directory.rmdir()
    except Exception as err:   # whatever it is, it must not cost the results
        _log.warning("the plots of %s could not be made, so it is saved without them: %s: %s",
                     what, type(err).__name__, err)
        shutil.rmtree(directory, ignore_errors=True)


def _write_csv(path: Path, table: pd.DataFrame) -> None:
    table.to_csv(path, index=False, encoding="utf-8", lineterminator="\n")


def _read_readings(path: Path) -> pd.DataFrame:
    """Read the table back exactly as ``readings_frame`` built it.

    The cells are read as text and converted here, because pandas' own number
    parsing can change the last digit in some versions, and because it would
    also turn text such as "NA" into a missing value.
    """
    text = path.read_bytes().decode("utf-8")
    # A complete file ends with a newline. Without this check, a file cut off
    # inside its last number would load with a wrong value.
    if not text.endswith("\n"):
        raise ValueError("the last line is incomplete")
    cells = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
    if list(cells.columns) != list(READINGS_DTYPES):
        raise ValueError(f"expected the columns {', '.join(READINGS_DTYPES)}, "
                         f"got {', '.join(cells.columns)}")
    convert = {
        "int64": int,
        "float64": lambda text: float(text) if text else math.nan,   # empty: a failed reading
        "object": lambda text: text or None,                         # empty: no error
    }
    return pd.DataFrame({
        column: pd.Series([convert[dtype](text) for text in cells[column]], dtype=dtype)
        for column, dtype in READINGS_DTYPES.items()
    })
