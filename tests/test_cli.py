"""The command line, "python -m src": T-ERR-6, T-ERR-8, T-BON-8, and the command-line parts
of T-CFG-2, T-CFG-3 and T-ERR-7.

Runs that start emulators use a subprocess, as a user would; the rest call
main() directly, which is faster.
"""
import re
import socket
import subprocess
import sys

import pytest

import src.__main__ as cli
from Ammeters.Entes_Ammeter import EntesAmmeter
from conftest import COMMANDS, REPO_ROOT, framework_config, free_ports, subprocess_env
from src.errors import ConfigError
from src.results.store import ResultStore
from src.simulation.faults import FAULT_MODES, FaultyEmulator
from src.testing.test_framework import AmmeterTestFramework
from test_store import make_run


def run_cli(*args, cwd, **env):
    """Run ``python -m src`` in ``cwd``, where its logs then go."""
    return subprocess.run(
        [sys.executable, "-m", "src", *map(str, args)], cwd=cwd, capture_output=True,
        encoding="utf-8", errors="replace", timeout=120,
        env=subprocess_env(PYTHONPATH=str(REPO_ROOT), **env))


def saved_runs(directory):
    return ResultStore(directory / "results").list()


# ----------------------------------------------------------------- T-ERR-6 ---

# Tests every ammeter with cp1252 output; expects exit code 0, a report of each, and nothing from the emulators.
def test_run_every_ammeter(tmp_path):
    result = run_cli("run", "--config", framework_config(tmp_path), cwd=tmp_path,
                     PYTHONIOENCODING="cp1252")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert result.stdout.count("Mean ± standard uncertainty") == 3
    assert "Connected by" not in result.stdout
    runs = saved_runs(tmp_path)
    assert list(runs["name"]) == list(COMMANDS)
    for run_id in runs["run_id"]:
        assert str(tmp_path / "results" / "runs" / run_id) in result.stdout


# Tests an ammeter whose command gets no reply, then a good one; expects both reported, and exit code 1.
def test_failed_readings_exit_with_1(tmp_path):
    config = framework_config(tmp_path, commands={"entes": "MEASURE_ENTES"})
    result = run_cli("run", "--ammeter", "entes", "circutor", "--config", config, cwd=tmp_path,
                     PYTHONIOENCODING="cp1252")
    assert result.returncode == 1, result.stderr
    assert "EmptyReplyError" in result.stdout
    assert "entes: 3 of 3 readings failed" in result.stderr
    assert "Traceback" not in result.stderr
    assert list(saved_runs(tmp_path)["status"]) == ["aborted", "completed"]


# Passes an invalid configuration; expects exit code 2, the setting named, and no run.
def test_invalid_configuration_exits_with_2(tmp_path):
    result = run_cli("run", "--config", framework_config(tmp_path, {"greenlee": 70000}),
                     cwd=tmp_path, PYTHONIOENCODING="cp1252")
    assert result.returncode == 2
    assert "ammeters.greenlee.port" in result.stderr
    assert "Traceback" not in result.stderr
    assert result.stdout == ""


# Starts the command line with cp1252 output; expects both streams switched to UTF-8, and a character that
# UTF-8 cannot write (as in a path Python could not decode) shown as an escape code.
def test_output_is_utf8(tmp_path):
    code = ("import sys, src.__main__ as cli; "
            f"cli.main(['list', '--config', {str(framework_config(tmp_path))!r}]); "
            "print('\\udce9', file=sys.stderr); "
            "print('\\udce9', sys.stdout.encoding, sys.stderr.encoding)")
    result = subprocess.run([sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True,
                            encoding="utf-8", timeout=60,
                            env=subprocess_env(PYTHONIOENCODING="cp1252"))
    assert result.stdout.splitlines()[-1] == r"\udce9 utf-8 utf-8", result.stderr
    assert result.stderr.strip() == r"\udce9"


# Interrupts a run with Ctrl+C; expects exit code 1 and a short message instead of a traceback.
def test_ctrl_c(in_tmp_path, capsys, monkeypatch):
    def interrupt(self, name):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli.AmmeterTestFramework, "run_test", interrupt)
    assert cli.main(["run", "--config", str(framework_config(in_tmp_path))]) == 1
    assert "Stopped" in capsys.readouterr().err


# ----------------------------------------------------------------- T-ERR-7 ---

# Occupies one port, then runs a test; expects exit code 2 and the port in the message.
def test_port_in_use_exits_with_2(in_tmp_path, capsys):
    ports = dict(zip(COMMANDS, free_ports(3)))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("localhost", ports["entes"]))
        other_program.listen()
        assert cli.main(["run", "--config", str(framework_config(in_tmp_path, ports))]) == 2
    assert str(ports["entes"]) in capsys.readouterr().err


# ----------------------------------------------------------------- T-ERR-8 ---

# The error each fault mode causes, for modes that make every reading fail.
FAULT_ERRORS = {"empty": "EmptyReplyError", "garbage": "InvalidReplyError",
                "non_finite": "InvalidReplyError", "delay": "AmmeterTimeoutError"}


# Simulates each fault for two ammeters; expects its error in both reports, exit code 1, and the fault named in
# the output and the logs. With "none", expects a normal run.
@pytest.mark.parametrize("mode", ["none", *FAULT_ERRORS])
def test_simulated_fault(tmp_path, mode):
    config = framework_config(tmp_path, dict(zip(["greenlee", "entes"], free_ports(2))), testing={
        "sampling": {"measurements_count": 5, "sampling_frequency_hz": 50},
        "request_timeout_seconds": 0.4})
    result = run_cli("run", "--simulate-fault", mode, "--config", config, cwd=tmp_path)
    assert result.returncode == (0 if mode == "none" else 1), result.stderr
    assert "Traceback" not in result.stderr
    assert f"simulate the fault: {mode}" in result.stdout
    store = ResultStore(tmp_path / "results")
    runs = [store.load(run_id) for run_id in store.list()["run_id"]]
    assert [run["ammeter"]["name"] for run in runs] == ["greenlee", "entes"]
    for run in runs:
        assert run["status"] == ("completed" if mode == "none" else "aborted")
        assert run["errors"]["by_type"] == ({} if mode == "none" else {FAULT_ERRORS[mode]: 3})
        report = (store.runs_dir / run["run_id"] / "report.md").read_text(encoding="utf-8")
        assert mode == "none" or f"| {FAULT_ERRORS[mode]} | 3 (first: " in report
    logs = tmp_path / "results" / "logs"
    for log in ("*_greenlee.log", "*_entes.log", "emulators.log"):
        [path] = logs.glob(log)
        assert f"the fault: {mode}" in path.read_text(encoding="utf-8")


# Simulates intermittent faults with the default number of samples; expects every kind of error, yet a run that
# finishes: a late reply must not make the next reading fail too.
def test_simulated_intermittent_faults(tmp_path):
    config = framework_config(tmp_path, {"entes": free_ports(1)[0]}, testing={
        "sampling": {"measurements_count": 50, "sampling_frequency_hz": 200},
        "request_timeout_seconds": 0.4})
    result = run_cli("run", "--simulate-fault", "intermittent", "--config", config, cwd=tmp_path)
    assert result.returncode == 1, result.stderr
    [run_id] = saved_runs(tmp_path)["run_id"]
    run = ResultStore(tmp_path / "results").load(run_id)
    assert run["status"] == "completed_with_errors"
    assert run["errors"]["failed_samples"] == 11   # fixed by the seed
    assert set(run["errors"]["by_type"]) == set(FAULT_ERRORS.values())
    assert run["readings"]["error"][0] is not None


# Asks for a fault while the emulators are not started, and for an unknown one; expects exit code 2, a clear
# message, and nothing measured.
def test_fault_that_cannot_be_simulated(in_tmp_path, capsys):
    config = str(framework_config(in_tmp_path, emulators={"start": False}))
    assert cli.main(["run", "--simulate-fault", "empty", "--config", config]) == 2
    captured = capsys.readouterr()
    assert "emulators.start: true" in captured.err and captured.out == ""
    with pytest.raises(SystemExit) as caught:
        cli.main(["run", "--simulate-fault", "explode", "--config", config])
    assert caught.value.code == 2
    assert "intermittent" in capsys.readouterr().err   # the message lists the modes
    with pytest.raises(ConfigError, match=f"'explode'; choose from {', '.join(FAULT_MODES)}"):
        AmmeterTestFramework(str(framework_config(in_tmp_path)), simulate_fault="explode")
    assert saved_runs(in_tmp_path).empty


# ----------------------------------------------------------------- T-BON-8 ---

# Adds a second Greenlee, and changes the sampling and the plots, all in the configuration; expects that
# ammeter tested with those settings.
def test_configuration_alone_adds_an_ammeter(tmp_path):
    ports = dict(zip([*COMMANDS, "greenlee_2"], free_ports(4)))
    ammeters = {name: {"port": port, "type": name.split("_")[0],
                       "command": COMMANDS[name.split("_")[0]]} for name, port in ports.items()}
    for count, plot_types in [(4, ["histogram"]), (6, ["timing", "time_series"])]:
        config = framework_config(
            tmp_path, ammeters=ammeters,
            testing={"sampling": {"measurements_count": count, "sampling_frequency_hz": 100}},
            analysis={"visualization": {"plot_types": plot_types}})
        result = run_cli("run", "--ammeter", "greenlee_2", "--config", config, cwd=tmp_path)
        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        last = saved_runs(tmp_path).iloc[-1]
        assert (last["name"], last["type"], last["samples"]) == ("greenlee_2", "greenlee", count)
        run_dir = tmp_path / "results" / "runs" / last["run_id"]
        assert {path.stem for path in (run_dir / "plots").iterdir()} == set(plot_types)
    assert len(saved_runs(tmp_path)) == 2


# --------------------------------------------------------- T-CFG-2, T-CFG-3 ---

# Names a good and an unknown ammeter; expects exit code 2 before anything is measured.
def test_unknown_ammeter_exits_with_2(in_tmp_path, capsys):
    config = framework_config(in_tmp_path)
    assert cli.main(["run", "--ammeter", "entes", "fluke", "--config", str(config)]) == 2
    captured = capsys.readouterr()
    assert "'fluke'" in captured.err and captured.out == ""
    assert saved_runs(in_tmp_path).empty


# Gives sampling values on the command line; expects them used instead of the file's, from another directory.
def test_sampling_options(tmp_path):
    result = run_cli("run", "--ammeter", "greenlee", "--count", "4", "--duration", "0.08",
                     "--config", framework_config(tmp_path), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "4 samples at 50 Hz, 0.08 s" in result.stdout
    assert list(saved_runs(tmp_path)["samples"]) == [4]


# Rounds the count down; expects run to show the warning once, and list, which takes no samples, not at all.
def test_rounding_warning_is_shown_only_by_run(tmp_path):
    config = framework_config(tmp_path, testing={
        "sampling": {"total_duration_seconds": 0.05, "sampling_frequency_hz": 50}})
    result = run_cli("run", "--config", config, cwd=tmp_path)
    assert result.stderr.count("Configuration warning: testing.sampling: ") == 1
    assert run_cli("list", "--config", config, cwd=tmp_path).stderr == ""


# Gives sampling values that cannot be used; expects exit code 2 and the option named.
@pytest.mark.parametrize("options, expected", [
    (["--count", "5"], "set at least two of --count, --duration, --frequency; got --count"),
    (["--count", "1", "--frequency", "10"], "--count: must be"),
    (["--count", "5", "--frequency", "nan"], "--frequency: must be"),
    (["--duration", "-1", "--frequency", "10"], "--duration: must be"),
    (["--count", "5", "--duration", "1", "--frequency", "10"], "--duration (1) and --frequency (10) disagree"),
    (["--duration", "1e200", "--frequency", "1e200"], "--duration x --frequency is too large"),
])
def test_invalid_sampling_options(tmp_path, capsys, options, expected):
    assert cli.main(["run", *options, "--config", str(framework_config(tmp_path))]) == 2
    assert expected in capsys.readouterr().err


# Gives arguments argparse rejects; expects exit code 2.
@pytest.mark.parametrize("arguments", [[], ["fly"], ["run", "--count", "many"], ["show"]])
def test_invalid_arguments_exit_with_2(arguments, capsys):
    with pytest.raises(SystemExit) as caught:
        cli.main(arguments)
    assert caught.value.code == 2


# ------------------------------------------------------------ list and show ---

@pytest.fixture
def stored(tmp_path):
    """A configuration whose results hold two runs; returns its path and the runs."""
    store = ResultStore(tmp_path / "results")
    runs = [store.save(make_run()),
            store.save(make_run(name="bench2", type="entes", values=(0.5,), errors={0: "EmptyReplyError: x"}))]
    return str(framework_config(tmp_path)), runs


# Lists the runs, all and filtered; expects the matching IDs only, and undefined figures shown as such.
@pytest.mark.parametrize("options, expected", [
    ([], [0, 1]), (["--ammeter", "greenlee"], [0]), (["--type", "entes"], [1]),
])
def test_list(stored, capsys, options, expected):
    config, runs = stored
    assert cli.main(["list", *options, "--config", config]) == 0
    output = capsys.readouterr().out
    assert [i for i, run in enumerate(runs) if run.run_id in output] == expected
    assert "2026-12-17 10:15:00 UTC" in output
    assert ("undefined" in output) == (1 in expected)


# Lists runs when none match; expects a message instead of an empty table.
def test_list_nothing(tmp_path, capsys):
    assert cli.main(["list", "--config", str(framework_config(tmp_path))]) == 0
    assert "No matching runs" in capsys.readouterr().out


# Shows a stored run while another program uses an emulator's port; expects its report, because show needs
# no emulators.
def test_show(stored, tmp_path, capsys):
    _, runs = stored
    ports = dict(zip(COMMANDS, free_ports(3)))
    config = str(framework_config(tmp_path, ports))
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("localhost", ports["greenlee"]))
        other_program.listen()
        assert cli.main(["show", runs[0].run_id, "--config", config]) == 0
    output = capsys.readouterr().out
    assert runs[0].run_id in output and re.search(r"Robust CV +\d", output)


# Chooses only the median in the configuration; expects run and show to leave the other statistics out.
def test_statistical_metrics_are_used(in_tmp_path, capsys):
    with FaultyEmulator(EntesAmmeter(0)) as emulator:
        config = str(framework_config(in_tmp_path, {"entes": emulator.port},
                                      emulators={"start": False},
                                      analysis={"statistical_metrics": ["median"]}))
        assert cli.main(["run", "--config", config]) == 0
    [run_id] = saved_runs(in_tmp_path)["run_id"]
    shown_by_run = capsys.readouterr().out
    assert cli.main(["show", run_id, "--config", config]) == 0
    for output in (shown_by_run, capsys.readouterr().out):
        assert "Median  " in output and "Maximum  " not in output


# Shows a run that does not exist, and text that is not an ID; expects exit code 1 and the text in the message.
@pytest.mark.parametrize("run_id", ["20261217T101500Z-greenlee-000000", "../runs"])
def test_show_unknown_run(stored, capsys, run_id):
    assert cli.main(["show", run_id, "--config", stored[0]]) == 1
    assert run_id in capsys.readouterr().err
