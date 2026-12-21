"""main.py: its settings, and running it as a user would (SETUP-1).

Covers T-SETUP-1, T-SETUP-2 and the main.py part of T-ERR-7.
"""
import re
import socket
import subprocess
import sys

import pytest

import main
from conftest import REPO_ROOT, free_ports, subprocess_env, write_config
from src.errors import ConfigError

DOCUMENTED = {
    "greenlee": (5000, b"MEASURE_GREENLEE -get_measurement"),
    "entes": (5001, b"MEASURE_ENTES -get_data"),
    "circutor": (5002, b"MEASURE_CIRCUTOR -get_measurement"),
}

# One line main.py prints for each reading it receives.
READING_LINE = re.compile(r"^Received current measurement from port (\d+): (\S+) A$", re.MULTILINE)


def _as_tuples(settings):
    return {name: (s.port, s.command) for name, s in settings.items()}


# --- T-SETUP-2: build_settings, without starting emulators -------------------

# Reads an empty config file; expects the documented ports and commands and no messages.
def test_setup_2_empty_configuration_gives_defaults(tmp_path):
    settings, messages = main.build_settings(write_config(tmp_path, text=""))
    assert _as_tuples(settings) == DOCUMENTED
    assert messages == []


# Reads a config with an empty ammeters section; expects the documented ports and commands.
def test_setup_2_supplied_layout_with_no_ammeters_gives_defaults(tmp_path):
    """The supplied config.yaml had an empty ammeters: section."""
    path = write_config(tmp_path, text="testing:\n  sampling:\n    measurements_count: NULL\nammeters:\n")
    settings, _ = main.build_settings(path)
    assert _as_tuples(settings) == DOCUMENTED


# Reads a config that sets only the ENTES port; expects that port and defaults for the rest.
def test_setup_2_one_port_set(tmp_path):
    settings, _ = main.build_settings(write_config(tmp_path, {"entes": {"port": 6001}}))
    expected = dict(DOCUMENTED, entes=(6001, DOCUMENTED["entes"][1]))
    assert _as_tuples(settings) == expected


# Reads a file that does not exist; expects the defaults and one message naming the file.
def test_setup_2_no_configuration_file(tmp_path):
    missing = tmp_path / "missing.yaml"
    settings, messages = main.build_settings(missing)
    assert _as_tuples(settings) == DOCUMENTED
    assert len(messages) == 1 and str(missing) in messages[0]


# Reads a config with a bad port value; expects a config error naming the setting.
@pytest.mark.parametrize("port", [0, 65536, -1, "5000", 50.5, True])
def test_setup_2_invalid_port(tmp_path, port):
    with pytest.raises(ConfigError) as caught:
        main.build_settings(write_config(tmp_path, {"greenlee": {"port": port}}))
    assert "ammeters.greenlee.port" in str(caught.value)


# Reads a file that is not valid YAML; expects a config error saying so.
def test_setup_2_invalid_yaml(tmp_path):
    with pytest.raises(ConfigError) as caught:
        main.build_settings(write_config(tmp_path, text="ammeters: [unclosed\n"))
    assert "not valid YAML" in str(caught.value)


# Reads a config whose command is empty, a number, or text that UTF-8 cannot write; expects a config error naming the setting.
@pytest.mark.parametrize("command", ["", 5, "\udce9"])
def test_setup_2_invalid_command(tmp_path, command):
    with pytest.raises(ConfigError) as caught:
        main.build_settings(write_config(tmp_path, {"entes": {"command": command}}))
    assert "ammeters.entes.command" in str(caught.value)


# Reads configs whose sections have the wrong shape; expects a config error naming the section.
@pytest.mark.parametrize("text, expected", [
    ("- greenlee\n", "expected a mapping of sections at the top level"),
    ("ammeters:\n  - greenlee\n", "ammeters: expected a mapping of ammeter names"),
    ("ammeters:\n  greenlee: 5000\n", "ammeters.greenlee: expected a mapping"),
])
def test_setup_2_wrong_shape(tmp_path, text, expected):
    with pytest.raises(ConfigError) as caught:
        main.build_settings(write_config(tmp_path, text=text))
    assert expected in str(caught.value)


# Passes a directory as the config file; expects a config error saying it cannot be read.
def test_setup_2_file_that_cannot_be_read(tmp_path):
    """A directory instead of a file."""
    with pytest.raises(ConfigError) as caught:
        main.build_settings(tmp_path)
    assert "cannot be read" in str(caught.value)


# Reads a config containing a non-ASCII byte; expects a config error asking for ASCII.
def test_setup_2_non_ascii_file(tmp_path):
    """Q12. Byte 0x81 is invalid in both UTF-8 and cp1252, so this fails the
    same way on every system."""
    path = tmp_path / "config.yaml"
    path.write_bytes(b"# \x81\nammeters:\n")
    with pytest.raises(ConfigError) as caught:
        main.build_settings(path)
    assert "ASCII" in str(caught.value)


# Reads a config with an unknown extra ammeter; expects it to be ignored.
def test_setup_2_extra_ammeters_are_ignored(tmp_path):
    path = write_config(tmp_path, {"greenlee_2": {"port": 7000, "type": "greenlee"}})
    settings, _ = main.build_settings(path)
    assert _as_tuples(settings) == DOCUMENTED


# Reads a config that puts two ammeters on port 5000; expects a config error naming the port.
def test_setup_2_two_ammeters_on_one_port(tmp_path):
    with pytest.raises(ConfigError) as caught:
        main.build_settings(write_config(tmp_path, {"circutor": {"port": 5000}}))
    assert "5000" in str(caught.value)


# Reads the repository's config/config.yaml; expects the documented ports and commands.
def test_setup_2_committed_configuration_uses_documented_values():
    settings, messages = main.build_settings(REPO_ROOT / "config" / "config.yaml")
    assert _as_tuples(settings) == DOCUMENTED
    assert messages == []


# --- T-SETUP-1: python main.py in a subprocess -------------------------------

def _config_on_free_ports(tmp_path, **commands):
    """A configuration on three free ports; ``commands`` replaces some commands."""
    ports = dict(zip(DOCUMENTED, free_ports(3)))
    ammeters = {}
    for name, port in ports.items():
        ammeters[name] = {"port": port}
        if name in commands:
            ammeters[name]["command"] = commands[name]
    return write_config(tmp_path, ammeters), ports


def _run_main(config_path, **env):
    return subprocess.run(
        [sys.executable, "main.py", "--config", str(config_path)], cwd=REPO_ROOT,
        capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        env=subprocess_env(**env))


def _readings(stdout):
    return {int(port): float(value) for port, value in READING_LINE.findall(stdout)}


# Runs main.py twice on the same ports; expects exit code 0 and a reading from each ammeter both times.
def test_setup_1_prints_a_reading_from_each_ammeter_twice_in_a_row(tmp_path):
    """Two runs on the same ports check the restart fix (Q7)."""
    config, ports = _config_on_free_ports(tmp_path)
    for _ in range(2):
        result = _run_main(config)
        assert result.returncode == 0, result.stderr
        readings = _readings(result.stdout)
        assert sorted(readings) == sorted(ports.values())


# Runs main.py with cp1252 output; expects exit code 0, all readings, and the ohm sign printed.
def test_setup_1_survives_cp1252_output(tmp_path):
    """The Greenlee emulator prints "Ω", which cp1252 cannot encode (design, 3.3)."""
    config, ports = _config_on_free_ports(tmp_path)
    result = _run_main(config, PYTHONIOENCODING="cp1252")
    assert result.returncode == 0, result.stderr
    assert sorted(_readings(result.stdout)) == sorted(ports.values())
    assert "Ω" in result.stdout


# Runs main.py with a wrong ENTES command; expects exit code 1, the error on stderr, and the other two readings.
def test_setup_1_failed_request_exits_with_1(tmp_path):
    """An ammeter whose command gets no reply: its error is printed, exit code 1."""
    config, ports = _config_on_free_ports(tmp_path, entes="MEASURE_ENTES")
    result = _run_main(config)
    assert result.returncode == 1
    assert "Request to entes failed" in result.stderr
    assert f"localhost:{ports['entes']}" in result.stderr
    # The other two still print their readings.
    assert sorted(_readings(result.stdout)) == sorted([ports["greenlee"], ports["circutor"]])


# Runs main.py with an out-of-range port; expects exit code 2, the setting named, and no readings.
def test_setup_1_invalid_configuration_exits_with_2(tmp_path):
    """Q13: input the user must fix gives exit code 2, before any emulator starts."""
    config = write_config(tmp_path, {"greenlee": {"port": 70000}})
    result = _run_main(config)
    assert result.returncode == main.EXIT_INVALID_INPUT == 2
    assert "ammeters.greenlee.port" in result.stderr
    assert _readings(result.stdout) == {}


# --- T-ERR-7, main.py part ---------------------------------------------------

# Occupies the CIRCUTOR port, then runs main.py; expects exit code 2, the port and --config on stderr, and no readings.
def test_err_7_port_in_use(tmp_path):
    config, ports = _config_on_free_ports(tmp_path)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as other_program:
        other_program.bind(("localhost", ports["circutor"]))
        other_program.listen()
        result = _run_main(config)
    assert result.returncode == 2  # Q13
    assert str(ports["circutor"]) in result.stderr
    assert "--config" in result.stderr
    assert _readings(result.stdout) == {}
