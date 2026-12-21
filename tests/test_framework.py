"""AmmeterTestFramework and the emulator process.

Covers T-API-1, T-API-2, T-ERR-5, the framework part of T-ERR-7, and the parts
of T-CFG-2, T-CFG-3 and T-RES-4 that need run_test().
"""
import multiprocessing
import os
import re
import signal
import socket
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

import pytest
from numpy.testing import assert_allclose
from pandas.testing import assert_frame_equal

from Ammeters import launcher
from Ammeters.client import request_current_from_ammeter
from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.launcher import EmulatorProcess, check_ports_free
from conftest import (
    COMMANDS, REPO_ROOT, framework_config, free_ports, subprocess_env, working_directory)
from src.errors import (
    AmmeterError, AmmeterTestError, AmmeterUnreachableError, ConfigError, ResultStoreError)
from src.simulation.faults import FaultyEmulator
from src.testing.test_framework import AmmeterTestFramework
from src.utils.config import sampling_override
from src.utils.logger import TestLogger as FrameworkLogger   # a name pytest does not collect


def key_tree(value):
    """The keys of a dictionary at every level, without the values."""
    if not isinstance(value, dict):
        return None
    return {key: key_tree(item) for key, item in value.items()}


def assert_no_emulators_left(ports) -> None:
    """The emulator process has ended, and its ports are free."""
    assert not [p for p in multiprocessing.active_children() if p.name == "ammeter-emulators"]
    check_ports_free("localhost", ports)


# ------------------------------------------------------- T-API-1, T-API-2 ---

@pytest.fixture(scope="module")
def three_runs(tmp_path_factory):
    """One run of each ammeter, taken by one framework; shared, because it starts the emulators."""
    directory = tmp_path_factory.mktemp("three_runs")
    ports = dict(zip(COMMANDS, free_ports(3)))
    with working_directory(directory):
        with AmmeterTestFramework(str(framework_config(directory, ports))) as framework:
            runs = framework.run_all()
        assert_no_emulators_left(ports.values())
    return directory, framework, runs


# Tests all three ammeters; expects a completed run of each, in the file's order, with every reading.
def test_run_test_works_for_every_ammeter(three_runs):
    _, _, runs = three_runs
    assert [run["ammeter"]["name"] for run in runs] == list(COMMANDS)
    for run in runs:
        assert run["status"] == "completed"
        assert run["statistics"]["n"] == len(run["readings"]) == 5
        assert (run["readings"]["value_a"] > 0).all()


# Reads the emulators' log; expects one start, and Greenlee's lines with the ohm sign in UTF-8.
def test_emulator_output_goes_to_the_log(three_runs):
    directory, _, _ = three_runs
    log = (directory / "results" / "logs" / "emulators.log").read_text(encoding="utf-8")
    assert log.count("Emulators started") == 1
    assert len(re.findall(r"Greenlee Ammeter - .*Ω", log)) == 5


# Compares the three run dictionaries; expects the same keys at every level.
def test_runs_have_the_same_structure(three_runs):
    _, _, runs = three_runs
    trees = [key_tree(run) for run in runs]
    assert trees[0] == trees[1] == trees[2]


# Reads the three saved reports; expects the same headings, and the BON-2 figures in each.
def test_reports_have_the_same_structure(three_runs):
    _, framework, runs = three_runs
    reports = [(framework.store.runs_dir / run["run_id"] / "report.md").read_text(encoding="utf-8")
               for run in runs]
    headings = [re.findall(r"^## .*", report, re.MULTILINE) for report in reports]
    assert headings[0] == headings[1] == headings[2]
    assert len(headings[0]) == 7
    for run, report in zip(runs, reports):
        assert run["run_id"] in report
        assert re.search(r"^\| Mean ± standard uncertainty \| \S+ ± \S+ A \|$", report, re.MULTILINE)
        assert f"| Robust CV | {run['consistency']['robust_cv']:.4g} |" in report
        assert f"| CV | {run['consistency']['cv']:.4g} |" in report


# Loads the saved runs by ID; expects exactly what run_test returned (T-RES-4).
def test_loaded_run_equals_the_returned_one(three_runs):
    _, framework, runs = three_runs
    for run in runs:
        loaded = framework.store.load(run["run_id"])
        assert_frame_equal(loaded["readings"], run["readings"], check_exact=True)
        assert {**loaded, "readings": None} == {**run, "readings": None}


# Reads one ammeter's log file; expects the saved run's ID in it.
def test_run_is_logged(three_runs):
    directory, _, runs = three_runs
    [log] = (directory / "results" / "logs").glob("*_greenlee.log")
    assert runs[0]["run_id"] in log.read_text(encoding="utf-8")


# ----------------------------------------------------------------- T-ERR-5 ---

# Tests an ammeter that fails about 30% of requests; expects the run to finish, each error counted by
# type and naming the ammeter, and statistics from the good readings only.
def test_intermittent_faults(in_tmp_path):
    count, options = 40, dict(mode="intermittent", fault_rate=0.3, seed=7,
                              intermittent_faults=("empty", "garbage", "non_finite"))
    # The same seed gives the same faults, so asking the client directly
    # shows what the run should record.
    expected = Counter()
    with FaultyEmulator(EntesAmmeter(0), **options) as emulator:
        for _ in range(count):
            try:
                request_current_from_ammeter(emulator.port, emulator.command)
            except AmmeterError as err:
                expected[type(err).__name__] += 1
    assert len(expected) == 2

    with FaultyEmulator(EntesAmmeter(0), **options) as emulator:
        config = framework_config(
            in_tmp_path, {"entes": emulator.port}, emulators={"start": False},
            testing={"sampling": {"measurements_count": count, "sampling_frequency_hz": 200},
                     "max_consecutive_failures": count})
        with AmmeterTestFramework(str(config)) as framework:
            run = framework.run_test("entes")

    assert run["status"] == "completed_with_errors"
    assert run["errors"] == {"failed_samples": sum(expected.values()), "by_type": dict(expected)}
    readings = run["readings"]
    good = readings["value_a"].dropna()
    assert run["statistics"]["n"] == len(good) == count - sum(expected.values())
    assert_allclose(run["statistics"]["mean"], good.mean())
    for error in readings["error"].dropna():
        assert f"entes (localhost:{emulator.port})" in error

    # The failures are in the log and in the report.
    [log] = (in_tmp_path / "results" / "logs").glob("*_entes.log")
    assert log.read_text(encoding="utf-8").count(" failed: ") == sum(expected.values())
    report = (framework.store.runs_dir / run["run_id"] / "report.md").read_text(encoding="utf-8")
    for kind, number in expected.items():
        assert f"| {kind} | {number} (first: entes (localhost:{emulator.port}): " in report


# ----------------------------------------------------------------- T-ERR-7 ---

# Occupies one port, then runs a test; expects an error naming the port and the way round it, and no run.
# Logs at ERROR; expects the traceback in the log file even so, and not on the console.
def test_port_in_use(in_tmp_path, capsys):
    ports = dict(zip(COMMANDS, free_ports(3)))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("localhost", ports["circutor"]))
        other_program.listen()
        with AmmeterTestFramework(str(framework_config(
                in_tmp_path, ports, logging={"level": "ERROR"}))) as framework:
            with pytest.raises(ConfigError) as caught:
                framework.run_test("greenlee")
    message = str(caught.value)
    assert str(ports["circutor"]) in message and "emulators.start: false" in message
    assert str(ports["greenlee"]) not in message
    assert framework.store.list().empty
    [log] = (in_tmp_path / "results" / "logs").glob("*_greenlee.log")
    assert "Traceback" in log.read_text(encoding="utf-8")
    assert "Traceback" not in capsys.readouterr().err


# --------------------------------------------------------- T-CFG-2, T-CFG-3 ---

# Asks for an ammeter that is not configured; expects an error listing the others, and no emulators started.
def test_unknown_ammeter(in_tmp_path):
    with AmmeterTestFramework(str(framework_config(in_tmp_path))) as framework:
        with pytest.raises(ConfigError, match="'fluke'.*greenlee, entes, circutor"):
            framework.run_test("fluke")
        assert framework._emulators is None


# Creates the framework with a missing file; expects a ConfigError, not the supplied loader's error.
def test_missing_configuration(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        AmmeterTestFramework(str(tmp_path / "missing.yaml"))


# Starts the framework from another directory; expects the repository's configuration and results folder.
def test_default_paths_do_not_depend_on_the_current_directory(in_tmp_path):
    framework = AmmeterTestFramework()
    assert framework.settings.config_path == REPO_ROOT / "config" / "config.yaml"
    assert framework.store.runs_dir == REPO_ROOT / "results" / "runs"
    assert list(framework.config["ammeters"]) == list(COMMANDS)   # the supplied attribute


# Passes command-line sampling values; expects the run to use them.
def test_sampling_override_is_used(in_tmp_path):
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = framework_config(in_tmp_path, {"entes": emulator.port}, emulators={"start": False})
        with AmmeterTestFramework(str(config), sampling_override(count=3, duration_s=0.03)) as framework:
            run = framework.run_test("entes")
    assert run["sampling"]["count"] == len(run["readings"]) == 3
    assert_allclose(run["sampling"]["frequency_hz"], 100)


# ------------------------------------------------ the emulator process (D1) ---

# Makes the emulators never become ready; expects an error naming the log, and the process stopped.
def test_emulators_not_ready_in_time(in_tmp_path, monkeypatch):
    ports = dict(zip(COMMANDS, free_ports(3)))

    def never_ready(host, ports, timeout, still_running):
        raise AmmeterUnreachableError(f"not ready after {timeout} s")

    monkeypatch.setattr(launcher, "wait_until_ready", never_ready)
    config = framework_config(in_tmp_path, ports, emulators={"ready_timeout_seconds": 0.1})
    with AmmeterTestFramework(str(config)) as framework:
        with pytest.raises(AmmeterUnreachableError, match=r"0\.1 s; see .*emulators\.log") as caught:
            framework.run_test("greenlee")
        # The full path, so that the user can find the file.
        assert Path(str(caught.value).split("; see ")[1]).is_absolute()
        assert_no_emulators_left(ports.values())


# Presses Ctrl+C (simulated) while the emulators start; expects the process stopped.
def test_ctrl_c_while_the_emulators_start(tmp_path, monkeypatch):
    def interrupt(host, ports, timeout, still_running):
        raise KeyboardInterrupt

    monkeypatch.setattr(launcher, "wait_until_ready", interrupt)
    ports = free_ports(1)
    emulators = EmulatorProcess([("entes", ports[0])], tmp_path / "emulators.log")
    with pytest.raises(KeyboardInterrupt):
        emulators.start(30)
    assert_no_emulators_left(ports)


# Runs a test, closes the framework twice and runs again; expects both runs to work on the same ports, and
# the emulators' log to keep the output of both.
def test_framework_can_be_used_again_after_close(in_tmp_path):
    ports = dict(zip(COMMANDS, free_ports(3)))
    framework = AmmeterTestFramework(str(framework_config(in_tmp_path, ports)))
    try:
        for _ in range(2):
            assert framework.run_test("circutor")["status"] == "completed"
            framework.close()
            framework.close()
            assert_no_emulators_left(ports.values())
    finally:
        framework.close()
    log = in_tmp_path / "results" / "logs" / "emulators.log"
    assert log.read_text(encoding="utf-8").count("Emulators started") == 2


# Kills a program that started the emulators, so that it cannot stop them; expects them to stop by themselves.
def test_emulators_stop_when_their_parent_is_killed(tmp_path):
    [port] = free_ports(1)
    script = tmp_path / "parent.py"
    script.write_text(
        "import sys, time\n"
        "from Ammeters.launcher import EmulatorProcess\n"
        "if __name__ == '__main__':\n"
        f"    EmulatorProcess([('entes', {port})], 'emulators.log').start(30)\n"
        "    print('ready', flush=True)\n"
        "    time.sleep(60)\n", encoding="ascii")
    parent = subprocess.Popen([sys.executable, str(script)], cwd=tmp_path, stdout=subprocess.PIPE,
                              env=subprocess_env(PYTHONPATH=str(REPO_ROOT)))
    try:
        assert parent.stdout.readline().strip() == b"ready"
        assert request_current_from_ammeter(port, COMMANDS["entes"].encode()) > 0
    finally:
        parent.kill()
        parent.wait(timeout=10)
        parent.stdout.close()
    deadline = time.monotonic() + 10
    while True:
        try:
            return check_ports_free("localhost", [port])
        except ConfigError:
            assert time.monotonic() < deadline, "the emulators are still running"
            time.sleep(0.1)


# Sends Ctrl+C's signal to the emulator process alone; expects it to keep serving until it is stopped.
@pytest.mark.skipif(sys.platform == "win32", reason="Windows cannot send SIGINT to one process")
def test_emulators_ignore_ctrl_c(tmp_path):
    [port] = free_ports(1)
    emulators = EmulatorProcess([("entes", port)], tmp_path / "emulators.log")
    emulators.start(30)
    try:
        os.kill(emulators._process.pid, signal.SIGINT)
        time.sleep(0.3)
        assert request_current_from_ammeter(port, COMMANDS["entes"].encode()) > 0
    finally:
        emulators.stop()


# Freezes the emulator process, so that it cannot end by itself; expects stop() to kill it.
@pytest.mark.skipif(sys.platform == "win32", reason="Windows has no SIGSTOP")
def test_frozen_emulators_are_killed(tmp_path, monkeypatch):
    monkeypatch.setattr(launcher, "_STOP_TIMEOUT_S", 0.2)
    ports = free_ports(1)
    emulators = EmulatorProcess([("entes", ports[0])], tmp_path / "emulators.log")
    emulators.start(30)
    os.kill(emulators._process.pid, signal.SIGSTOP)
    emulators.stop()
    assert_no_emulators_left(ports)


# Runs a script that ends without stopping the emulators; expects it to end, and the emulators too.
def test_script_that_never_stops_the_emulators(tmp_path):
    [port] = free_ports(1)
    script = tmp_path / "script.py"
    script.write_text(
        "from Ammeters.launcher import EmulatorProcess\n"
        "if __name__ == '__main__':\n"
        f"    emulators = EmulatorProcess([('entes', {port})], 'emulators.log')\n"
        "    emulators.start(30)\n", encoding="ascii")
    subprocess.run([sys.executable, str(script)], cwd=tmp_path, timeout=40, check=True,
                   env=subprocess_env(PYTHONPATH=str(REPO_ROOT)))
    check_ports_free("localhost", [port])


# Runs a script that lacks the __name__ check; expects an error that says what is missing, at once: the
# ready timeout is far longer than the test may take.
def test_script_without_the_name_check(tmp_path):
    script = tmp_path / "script.py"
    script.write_text(
        "from Ammeters.launcher import EmulatorProcess\n"
        f"EmulatorProcess([('entes', {free_ports(1)[0]})], 'emulators.log').start(600)\n",
        encoding="ascii")
    result = subprocess.run([sys.executable, str(script)], cwd=tmp_path, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=60,
                            env=subprocess_env(PYTHONPATH=str(REPO_ROOT)))
    assert 'must do so under: if __name__ == "__main__"' in result.stderr
    assert "their process has ended; the cause is on the console" in result.stderr


# ------------------------------------------------- settings that reach a run ---

# Sets a short timeout for an ammeter that replies late; expects timeouts that name it, and an aborted run.
def test_request_timeout_is_used(in_tmp_path):
    with FaultyEmulator(EntesAmmeter(0), mode="delay", delay_s=5) as emulator:
        config = framework_config(
            in_tmp_path, {"entes": emulator.port}, emulators={"start": False},
            testing={"sampling": {"measurements_count": 5, "sampling_frequency_hz": 50},
                     "request_timeout_seconds": 0.1, "max_consecutive_failures": 1})
        with AmmeterTestFramework(str(config)) as framework:
            run = framework.run_test("entes")
    assert run["status"] == "aborted"
    assert run["errors"] == {"failed_samples": 1, "by_type": {"AmmeterTimeoutError": 1}}
    assert "no reply within 0.1 s" in run["readings"]["error"][0]


# Rounds the count down at two log levels; expects the warning in the log at INFO, and an empty log at ERROR.
@pytest.mark.parametrize("level, logged", [("INFO", True), ("ERROR", False)])
def test_log_level_and_configuration_warning(in_tmp_path, level, logged):
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = framework_config(
            in_tmp_path, {"entes": emulator.port}, emulators={"start": False},
            testing={"sampling": {"total_duration_seconds": 0.05, "sampling_frequency_hz": 50}},
            logging={"level": level})
        with AmmeterTestFramework(str(config)) as framework:
            framework.run_test("entes")
    [log] = (in_tmp_path / "results" / "logs").glob("*_entes.log")
    text = log.read_text(encoding="utf-8")
    assert ("taking 2 samples" in text) == logged
    assert (text == "") != logged


# ----------------------------------------------------------- other failures ---

# Logs a character that UTF-8 cannot write, as in a path Python could not decode; expects an escape code.
def test_log_accepts_undecodable_paths(in_tmp_path):
    log = FrameworkLogger("undecodable")
    log.info("caf\udce9")
    log.close()
    [log] = (in_tmp_path / "results" / "logs").glob("*_undecodable.log")
    assert r"caf\udce9" in log.read_text(encoding="utf-8")


# Puts a file where the results folder goes; expects an error before any reading is taken.
def test_unusable_results_folder_is_found_before_measuring(in_tmp_path, monkeypatch):
    def measure(*args):
        raise AssertionError("a reading was taken")

    monkeypatch.setattr("src.testing.test_framework.take_samples", measure)
    (in_tmp_path / "a_file").write_text("", encoding="ascii")
    config = framework_config(in_tmp_path, emulators={"start": False},
                              result_management={"results_dir": str(in_tmp_path / "a_file")})
    with AmmeterTestFramework(str(config)) as framework:
        with pytest.raises(ResultStoreError, match="a_file"):
            framework.run_test("entes")


# Puts a folder where the emulators' log goes; expects the framework's own error, not a bare OSError.
def test_emulator_log_cannot_be_written(in_tmp_path):
    (in_tmp_path / "results" / "logs" / "emulators.log").mkdir(parents=True)
    with AmmeterTestFramework(str(framework_config(in_tmp_path))) as framework:
        with pytest.raises(AmmeterTestError, match="cannot start the emulators"):
            framework.run_test("entes")


# Puts a file where the log folder goes; expects the framework's own error, not a bare OSError.
def test_log_folder_cannot_be_created(in_tmp_path):
    config = framework_config(in_tmp_path, result_management={"results_dir": str(in_tmp_path / "out")})
    (in_tmp_path / "results").write_text("a file", encoding="ascii")
    with AmmeterTestFramework(str(config)) as framework:
        with pytest.raises(AmmeterTestError, match="log file"):
            framework.run_test("entes")


# Makes the report fail; expects the run saved with its readings but no report, and a warning naming the run.
def test_failed_report_does_not_lose_the_run(in_tmp_path, monkeypatch, caplog):
    def fail(run, metrics):
        raise KeyError("mean")

    monkeypatch.setattr("src.testing.test_framework.run_markdown", fail)
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = framework_config(in_tmp_path, {"entes": emulator.port}, emulators={"start": False})
        with AmmeterTestFramework(str(config)) as framework:
            run = framework.run_test("entes")
    assert len(framework.store.load(run["run_id"])["readings"]) == 5
    [saved] = framework.store.runs_dir.iterdir()
    assert sorted(path.name for path in saved.iterdir()) == ["readings.csv", "run.json"]
    assert run["run_id"] in caplog.text and "KeyError: 'mean'" in caplog.text


# Tests one ammeter with two frameworks in different folders and at different levels; expects each to write
# its own log file, at its own level.
def test_each_framework_has_its_own_log(tmp_path):
    texts = []
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        for level in ("ERROR", "INFO"):
            directory = tmp_path / level
            directory.mkdir()
            with working_directory(directory):
                config = framework_config(directory, {"entes": emulator.port},
                                          emulators={"start": False}, logging={"level": level})
                with AmmeterTestFramework(str(config)) as framework:
                    framework.run_test("entes")
            [log] = (directory / "results" / "logs").glob("*_entes.log")
            texts.append(log.read_text(encoding="utf-8"))
    assert texts[0] == "" and texts[1].count("Saved run") == 1


# Stops a run with Ctrl+C and with an unexpected error (both simulated); expects the reason in the log file,
# and no traceback on the console.
@pytest.mark.parametrize("error", [KeyboardInterrupt, ZeroDivisionError])
def test_every_stop_is_logged(in_tmp_path, monkeypatch, capsys, error):
    def stop(*args):
        raise error

    monkeypatch.setattr("src.testing.test_framework.take_samples", stop)
    config = framework_config(in_tmp_path, emulators={"start": False})
    with AmmeterTestFramework(str(config)) as framework:
        with pytest.raises(error):
            framework.run_test("entes")
    [log] = (in_tmp_path / "results" / "logs").glob("*_entes.log")
    assert f"stopped by {error.__name__}" in log.read_text(encoding="utf-8")
    assert "Traceback" not in capsys.readouterr().err
