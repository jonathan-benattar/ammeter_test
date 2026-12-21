"""TestRun and ResultStore: T-RES-1 to T-RES-5 (RES-1 to RES-3, ERR-1, D4, D5).

The runs are built here from made-up samples. The part of T-RES-4 that uses
run_test() is in test_framework.py, and the comparison part in test_comparison.py.
"""
import dataclasses
import json
import platform
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import pytest
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from src.analysis.statistics import NO_READINGS
from src.errors import ResultStoreError
from src.results import store as store_module
from src.results.models import FIGURE, MAPPING, RUN_FORMAT, TEXT, Sample, TestRun
from src.results.store import ResultStore
from src.testing.sampler import ABORTED, COMPLETED, COMPLETED_WITH_ERRORS, SamplingResult
from src.utils.config import AmmeterSpec, SamplingSettings

START = datetime(2026, 12, 17, 10, 15, 0, 123456, tzinfo=timezone.utc)

# Text that a careless CSV round trip would damage.
AWKWARD_ERROR = 'InvalidReplyError: entes (localhost:5001): got "1,5 Ω"\nNA'


def make_run(name="greenlee", type=None, start=START, values=(0.1, 1 / 3, 2e-17, 7.25),
             errors=None, status=None) -> TestRun:
    """A run whose readings are ``values``; ``errors`` maps a sample's index to its error."""
    errors = errors or {}
    samples = tuple(
        Sample(index=i, scheduled_s=i / 10, actual_s=i / 10 + 1e-4 / 3,
               timestamp=(start + timedelta(seconds=i / 10)).isoformat(), latency_s=0.001,
               value_a=None if i in errors else value, error=errors.get(i))
        for i, value in enumerate(values))
    count = len(samples)
    result = SamplingResult(samples, status or (COMPLETED_WITH_ERRORS if errors else COMPLETED),
                            start.isoformat(),
                            (start + timedelta(seconds=count / 10)).isoformat(), count / 10)
    spec = AmmeterSpec(name, type or name, "Ohm's law", "localhost", 5000,
                       "MEASURE_GREENLEE -get_measurement",
                       SamplingSettings(count, count / 10, 10.0))
    return TestRun.from_sampling(spec, 1.0, result)


def assert_runs_equal(actual: dict, expected: dict) -> None:
    """Compare two run dictionaries, including the table of readings and its types."""
    actual, expected = dict(actual), dict(expected)
    assert_frame_equal(actual.pop("readings"), expected.pop("readings"), check_exact=True)
    assert actual == expected


@pytest.fixture
def store(tmp_path) -> ResultStore:
    return ResultStore(tmp_path / "results")


# ----------------------------------------------------------------- T-RES-1 ---

# Saves 1,000 runs of one ammeter with the same start time; expects 1,000 distinct IDs, all stored.
@pytest.mark.slow
def test_runs_in_the_same_second_get_distinct_ids(store):
    run = make_run(values=(1.0, 2.0))
    ids = {store.save(run).run_id for _ in range(1000)}
    assert len(ids) == 1000
    assert {path.name for path in store.runs_dir.iterdir()} == ids


# Makes the random part repeat once; expects the second save to draw again, and the first run unchanged.
def test_repeated_random_part_draws_a_new_id(store, monkeypatch):
    parts = iter(["aaaaaa", "aaaaaa", "bbbbbb"])
    monkeypatch.setattr(store_module.secrets, "token_hex", lambda nbytes: next(parts))
    first, second = store.save(make_run()), store.save(make_run(values=(5.0, 6.0)))
    assert first.run_id == "20261217T101500Z-greenlee-aaaaaa"
    assert second.run_id == "20261217T101500Z-greenlee-bbbbbb"
    assert_runs_equal(store.load(first.run_id), first.to_dict())
    assert len(list(store.runs_dir.iterdir())) == 2


# Makes the random part repeat forever; expects an error instead of an endless loop or an overwritten run.
def test_no_unused_id_is_an_error(store, monkeypatch):
    monkeypatch.setattr(store_module.secrets, "token_hex", lambda nbytes: "aaaaaa")
    first = store.save(make_run())
    with pytest.raises(ResultStoreError, match="unused ID"):
        store.save(make_run(values=(5.0, 6.0)))
    assert_runs_equal(store.load(first.run_id), first.to_dict())


# Leaves another process's temporary directory in place; expects its ID not to be used.
def test_id_being_saved_by_another_process_is_not_used(store, monkeypatch):
    parts = iter(["aaaaaa", "bbbbbb"])
    monkeypatch.setattr(store_module.secrets, "token_hex", lambda nbytes: next(parts))
    other = store.runs_dir / ".tmp-20261217T101500Z-greenlee-aaaaaa"
    other.mkdir(parents=True)
    assert store.save(make_run()).run_id.endswith("-bbbbbb")
    assert other.is_dir()


# Saves a run started at 01:30 in UTC+2; expects the UTC time, on the previous day, in the ID.
def test_id_uses_utc(store):
    start = datetime(2026, 12, 18, 1, 30, tzinfo=timezone(timedelta(hours=2)))
    assert store.save(make_run(start=start)).run_id.startswith("20261217T233000Z-greenlee-")


# ----------------------------------------------------------------- T-RES-2 ---

# Makes the CSV writer fail after writing half a file, by an error or by Ctrl+C; expects no trace of the
# new run, and the earlier run unchanged.
@pytest.mark.parametrize("failure, raised", [
    (OSError("disk full"), ResultStoreError),
    (KeyboardInterrupt(), KeyboardInterrupt),
])
def test_failed_save_leaves_nothing_behind(store, monkeypatch, failure, raised):
    earlier = store.save(make_run())

    def write_half_then_fail(path, readings):
        path.write_text("index,sched", encoding="utf-8")
        raise failure

    monkeypatch.setattr(store_module, "_write_csv", write_half_then_fail)
    with pytest.raises(raised) as caught:
        store.save(make_run(name="entes"))
    if raised is ResultStoreError:
        assert "entes" in str(caught.value) and "disk full" in str(caught.value)
        assert caught.value.__cause__ is failure
    assert [path.name for path in store.runs_dir.iterdir()] == [earlier.run_id]
    assert_runs_equal(store.load(earlier.run_id), earlier.to_dict())


# Uses a results directory that is really a file; expects ResultStoreError, not a bare OSError.
def test_unusable_results_directory_is_a_store_error(tmp_path):
    blocker = tmp_path / "results"
    blocker.write_text("not a directory", encoding="ascii")
    with pytest.raises(ResultStoreError, match="cannot save the run of greenlee"):
        ResultStore(blocker).save(make_run())


# ----------------------------------------------------------------- T-RES-3 ---

# Saves a run and reads run.json directly; expects the RES-2 metadata, and no computer name.
def test_run_json_contains_the_metadata(store):
    saved = store.save(make_run(name="greenlee_2", type="greenlee"))
    text = (store.runs_dir / saved.run_id / "run.json").read_text(encoding="utf-8")
    run = json.loads(text)
    assert run["schema_version"] == 1
    assert run["run_id"] == saved.run_id
    assert run["ammeter"] == {
        "name": "greenlee_2", "type": "greenlee", "method": "Ohm's law", "host": "localhost",
        "port": 5000, "command": "MEASURE_GREENLEE -get_measurement"}
    assert run["started_at"] == START.isoformat()
    assert run["finished_at"] == (START + timedelta(seconds=0.4)).isoformat()
    assert run["sampling"] == {"count": 4, "duration_s": 0.4, "frequency_hz": 10.0,
                               "request_timeout_s": 1.0}
    assert set(run["environment"]) == {"python", "platform"}
    assert run["environment"]["python"] == platform.python_version()


# Saves a run whose fourth sample is 20 ms late and whose first is on time; expects the timing summary in run.json.
def test_run_json_contains_the_timing_summary(store):
    run = make_run()
    samples = tuple(dataclasses.replace(s, actual_s=s.scheduled_s + (0.02 if s.index == 3 else 0))
                    for s in run.samples)
    result = SamplingResult(samples, COMPLETED, run.started_at, run.finished_at, 0.5)
    saved = store.save(TestRun.from_sampling(run.ammeter, 1.0, result))
    timing = store.load(saved.run_id)["timing"]
    assert list(timing) == ["duration_s", "mean_lateness_s", "max_lateness_s",
                            "achieved_frequency_hz"]
    assert_allclose(list(timing.values()), [0.5, 0.005, 0.02, 8.0])


# Saves a run with no samples and no elapsed time; expects null for the figures that cannot be calculated,
# with the reasons for the statistics, and the run to load back equal.
def test_undefined_figures_are_null_with_a_reason(store):
    result = SamplingResult((), ABORTED, START.isoformat(), START.isoformat(), 0.0)
    saved = store.save(TestRun.from_sampling(make_run().ammeter, 1.0, result))
    run = store.load(saved.run_id)
    assert run["timing"] == {"duration_s": 0.0, "mean_lateness_s": None, "max_lateness_s": None,
                             "achieved_frequency_hz": None}
    assert run["statistics"]["mean"] is None
    assert run["undefined_reasons"]["mean"] == run["undefined_reasons"]["robust_cv"] == NO_READINGS
    assert_runs_equal(run, saved.to_dict())


# Builds a run with three failures of two types; expects them counted by type and left out of the statistics.
def test_failed_readings_are_counted_and_not_analysed():
    run = make_run(values=(1.0, 0, 3.0, 0, 0), errors={
        1: "EmptyReplyError: x (h:1): no data", 3: "AmmeterTimeoutError: x (h:1): late",
        4: "AmmeterTimeoutError: x (h:1): late"}).to_dict()
    assert run["errors"] == {"failed_samples": 3,
                             "by_type": {"AmmeterTimeoutError": 2, "EmptyReplyError": 1}}
    assert (run["statistics"]["n"], run["statistics"]["mean"]) == (2, 2.0)


# ----------------------------------------------------------------- T-RES-4 ---

# Saves and loads a good run, one with an awkward error message, and an aborted run with no readings;
# expects each to come back equal, down to the last digit.
@pytest.mark.parametrize("run", [
    make_run(),
    make_run(errors={1: AWKWARD_ERROR}),
    make_run(values=(0, 0, 0), errors=dict.fromkeys(range(3), "EmptyReplyError: x"),
             status=ABORTED),
], ids=["completed", "with_errors", "aborted"])
def test_loaded_run_equals_the_saved_one(store, run):
    saved = store.save(run)
    assert_runs_equal(store.load(saved.run_id), saved.to_dict())
    # Saving changes nothing but the ID.
    assert dataclasses.replace(saved, run_id=None) == run


# Loads the readings; expects a DataFrame whose missing value and missing error are nan and None.
def test_loaded_readings_are_a_dataframe(store):
    saved = store.save(make_run(values=(1.0, 0.0), errors={1: AWKWARD_ERROR}))
    readings = store.load(saved.run_id)["readings"]
    assert isinstance(readings, pd.DataFrame)
    assert list(readings["error"]) == [None, AWKWARD_ERROR]
    assert readings["value_a"][0] == 1.0 and pd.isna(readings["value_a"][1])


# Lists three runs, saved out of order, with each filter; expects the matching ones, oldest first.
def test_list_filters_by_name_type_and_date(store):
    day = timedelta(days=1)
    late = store.save(make_run(name="entes", start=START + 2 * day)).run_id
    early = store.save(make_run(name="greenlee", start=START)).run_id
    middle = store.save(make_run(name="greenlee_2", type="greenlee", start=START + day)).run_id

    def ids(**filters):
        return list(store.list(**filters)["run_id"])

    assert ids() == [early, middle, late]
    assert ids(name="greenlee") == [early]
    assert ids(type="greenlee") == [early, middle]
    assert ids(since=date(2026, 12, 18)) == [middle, late]
    assert ids(since="2026-12-18") == [middle, late]
    # A time is compared exactly, and in its own time zone.
    assert ids(since=START + day) == [middle, late]
    assert ids(since="2026-12-18T12:15:01+02:00") == [late]
    assert ids(since="2026-12-18T11:00:00+02:00") == [middle, late]   # 09:00 UTC
    assert ids(type="greenlee", since="2026-12-18") == [middle]
    assert ids(name="circutor") == []


# Lists two runs started in the same second, whose IDs sort the other way round; expects the order of their start times.
def test_list_orders_runs_within_one_second(store):
    second = store.save(make_run(name="entes", start=START + timedelta(milliseconds=500))).run_id
    first = store.save(make_run(name="greenlee", start=START)).run_id
    assert second < first
    assert list(store.list()["run_id"]) == [first, second]


# Lists a run with one failed reading; expects its row to hold the figures from the run.
def test_list_shows_each_run(store):
    saved = store.save(make_run(values=(1.0, 0, 3.0), errors={1: "EmptyReplyError: x"}))
    table = store.list()
    assert isinstance(table, pd.DataFrame)
    row = table.iloc[0]
    assert (row["run_id"], row["name"], row["type"], row["samples"], row["status"], row["mean"]) \
        == (saved.run_id, "greenlee", "greenlee", 3, COMPLETED_WITH_ERRORS, 2.0)
    assert row["started_at"] == START
    assert row["robust_cv"] == saved.analysis.consistency.robust_cv


# Lists a store with no runs, then one whose only run has no figures; expects the same columns and types.
def test_list_types_do_not_depend_on_the_runs(store):
    empty = store.list()
    assert len(empty) == 0
    store.save(make_run(values=(0, 0), errors=dict.fromkeys(range(2), "EmptyReplyError: x")))
    table = store.list()
    assert list(table.columns) == list(empty.columns)
    for column, dtype in (("samples", "int64"), ("mean", "float64"), ("robust_cv", "float64")):
        assert table[column].dtype == empty[column].dtype == dtype
    assert len(store.list(since="2026-12-18")) == 0


# Checks a store that can be used; expects no error and nothing left in the folder.
def test_check_usable_leaves_nothing_behind(store):
    store.check_usable()
    assert list(store.runs_dir.iterdir()) == []


# Fills the disk half-way through writing the report (simulated); expects the run saved without the partial file.
def test_partial_report_is_removed(store, monkeypatch, caplog):
    def write_part(path, data):
        with open(path, "wb") as f:
            f.write(data[:3])
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_bytes", write_part)
    run = store.save(make_run(), report=lambda saved: "the report")
    assert sorted(p.name for p in (store.runs_dir / run.run_id).iterdir()) == ["readings.csv", "run.json"]
    assert "disk full" in caplog.text


# ----------------------------------------------------------------- T-RES-5 ---

# Adds a leftover temporary directory, a stray file and a damaged run; expects only the damaged run warned
# about, and the good run listed.
def test_list_skips_what_it_cannot_read(store, caplog):
    good = store.save(make_run()).run_id
    (store.runs_dir / ".tmp-20261217T101500Z-greenlee-aaaaaa").mkdir()
    (store.runs_dir / "notes.txt").write_text("x", encoding="ascii")
    damaged = store.runs_dir / "20261217T101500Z-entes-000000"
    damaged.mkdir()
    (damaged / "run.json").write_text("{", encoding="ascii")
    assert list(store.list()["run_id"]) == [good]
    assert len(caplog.records) == 1 and damaged.name in caplog.text


# Replaces one value in a run's run.json with one of the wrong kind; expects list to skip that run with a
# warning and still show the good one.
@pytest.mark.parametrize("section, key, value", [
    ("statistics", "mean", "x"),
    ("statistics", "mean", 10 ** 400),
    ("statistics", "n", None),
    ("statistics", "n", -1),
    ("statistics", "n", True),
    ("statistics", "n", float("inf")),
    ("statistics", "n", 10 ** 30),
    ("errors", "failed_samples", "x"),
    (None, "started_at", None),
    (None, "started_at", "yesterday"),
    (None, "ammeter", "x"),
    (None, "statistics", None),
    (None, "run_id", "20261217T101500Z-greenlee-ffffff"),
])
def test_list_skips_a_run_with_a_wrong_value(store, caplog, section, key, value):
    good, bad = store.save(make_run()).run_id, store.save(make_run()).run_id
    path = store.runs_dir / bad / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    (run if section is None else run[section])[key] = value
    path.write_text(json.dumps(run), encoding="utf-8")
    assert list(store.list()["run_id"]) == [good]
    assert len(caplog.records) == 1 and bad in caplog.text


# Cuts readings.csv off between two lines, inside a line, and inside the last number (7.25 becomes 7.2);
# expects an error, not a run with missing or wrong readings.
@pytest.mark.parametrize("cut, message", [
    (lambda text: "".join(text.splitlines(keepends=True)[:3]), "expected 4 samples"),
    (lambda text: text[:-25], "last line is incomplete"),
    (lambda text: text[:-3], "last line is incomplete"),
])
def test_loading_cut_off_readings_is_an_error(store, cut, message):
    run_id = store.save(make_run()).run_id
    path = store.runs_dir / run_id / "readings.csv"
    path.write_text(cut(path.read_text(encoding="utf-8")), encoding="utf-8")
    with pytest.raises(ResultStoreError, match=message):
        store.load(run_id)


# Loads an unknown ID, and text that is not an ID, such as a path; expects an error naming it.
@pytest.mark.parametrize("run_id, message", [
    ("20261217T101500Z-greenlee-ffffff", "not found"),
    ("../runs", "not a run ID"),
    ("", "not a run ID"),
])
def test_loading_an_unknown_run_is_an_error(store, run_id, message):
    store.save(make_run())
    with pytest.raises(ResultStoreError, match=message) as caught:
        store.load(run_id)
    assert run_id in str(caught.value)


def format_entries(part=RUN_FORMAT, path=()):
    """Every entry of ``RUN_FORMAT``, as (path of keys, what it holds)."""
    for key, expected in part.items():
        yield (*path, key), expected
        if isinstance(expected, dict):
            yield from format_entries(expected, (*path, key))


# Compares RUN_FORMAT with a run's metadata; expects the same entries, so a new entry cannot be left unchecked.
def test_run_format_describes_every_entry():
    def keys(part, expected):
        return {key: keys(part[key], expected[key]) if isinstance(expected[key], dict) else None
                for key in part}

    metadata = make_run().metadata()
    assert keys(metadata, RUN_FORMAT) == keys(RUN_FORMAT, RUN_FORMAT)


# Removes each entry of run.json in turn, then gives it values of the wrong kind; expects load to raise an
# error naming the entry, and list to skip the run.
@pytest.mark.parametrize("path, expected", list(format_entries()),
                         ids=[".".join(path) for path, _ in format_entries()])
def test_every_entry_of_run_json_is_checked(store, path, expected):
    run_id = store.save(make_run()).run_id
    file = store.runs_dir / run_id / "run.json"
    original = file.read_text(encoding="utf-8")
    remove = object()
    wrong = [remove, True, [], float("nan"), 10 ** 400]
    if expected != FIGURE:
        wrong.append(None)
    if expected != MAPPING and not isinstance(expected, dict):
        wrong.append({})
    if expected != TEXT:
        wrong.append("x")
    for value in wrong:
        run = json.loads(original)
        section = run
        for key in path[:-1]:
            section = section[key]
        if value is remove:
            del section[path[-1]]
        else:
            section[path[-1]] = value
        file.write_text(json.dumps(run), encoding="utf-8")
        with pytest.raises(ResultStoreError, match=f"is damaged: .*{path[-1]}|{path[-1]} must be"):
            store.load(run_id)
        assert len(store.list()) == 0


# Damages a stored run in several ways; expects an error naming the run and the file.
@pytest.mark.parametrize("file, content, message", [
    ("run.json", "{", "run.json"),
    ("run.json", "[]", "schema_version"),
    ("run.json", "[" * 100_000, "run.json"),
    ("run.json", '{"schema_version": 1, "statistics": {"n": Infinity}, '
                 '"errors": {"failed_samples": 0}}', "is damaged"),
    ("run.json", '{"schema_version": 2}', "schema_version must be 1, got 2"),
    ("run.json", '{"schema_version": 1}', "is damaged"),
    ("run.json", None, "run.json"),
    ("readings.csv", "index\nx\n", "readings.csv"),
    ("readings.csv", "index\n1\n", "expected the columns index, scheduled_s"),
    ("readings.csv", "", "readings.csv"),
    ("readings.csv", "index,scheduled_s,actual_s,timestamp,latency_s,value_a,error\n"
                     f"{10 ** 30},0,0,t,0,1,\n", "readings.csv"),
    ("readings.csv", None, "readings.csv"),
])
def test_loading_a_damaged_run_is_an_error(store, file, content, message):
    run_id = store.save(make_run()).run_id
    path = store.runs_dir / run_id / file
    path.unlink() if content is None else path.write_text(content, encoding="utf-8")
    with pytest.raises(ResultStoreError, match=message) as caught:
        store.load(run_id)
    assert run_id in str(caught.value)
