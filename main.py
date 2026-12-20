import argparse
import sys
import threading
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional, Tuple

import yaml

from Ammeters.Circutor_Ammeter import CircutorAmmeter
from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.Greenlee_Ammeter import GreenleeAmmeter
from Ammeters.client import request_current_from_ammeter
from Ammeters.launcher import check_ports_free, wait_until_ready
from src.errors import AmmeterError, ConfigError
from src.utils.config import load_config

# Starts the three supplied emulators, requests one reading from each, and
# prints it (SETUP-1). Ports and commands come from config/config.yaml (Q1);
# any value the file leaves out takes the default below. The framework itself
# is run with "python -m src".

# The emulators always listen on localhost, so "host" in config.yaml is ignored here.
HOST = "localhost"

# Default configuration file, next to this script.
DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "config" / "config.yaml"

# How long to wait for the emulators to accept connections, in seconds.
# Same as the framework's default emulators.ready_timeout_seconds.
READY_TIMEOUT_S = 10.0

# Exit codes, the same as the framework's command line (Q13).
EXIT_OK = 0             # a reading was received from every ammeter
EXIT_FAILED = 1         # a request failed, or the emulators did not start in time
EXIT_INVALID_INPUT = 2  # the configuration cannot be used, or a port is in use; argparse also uses 2


class AmmeterSetting(NamedTuple):
    """Where one emulator listens, and the command that asks it for a reading."""
    port: int
    command: bytes


# main.py always runs these three ammeters; other ammeters in config.yaml are
# for the framework and are ignored here.
DEFAULT_SETTINGS: Dict[str, AmmeterSetting] = {
    "greenlee": AmmeterSetting(5000, b"MEASURE_GREENLEE -get_measurement"),
    "entes": AmmeterSetting(5001, b"MEASURE_ENTES -get_data"),
    "circutor": AmmeterSetting(5002, b"MEASURE_CIRCUTOR -get_measurement"),
}


def build_settings(config_path) -> Tuple[Dict[str, AmmeterSetting], List[str]]:
    """Return the port and command of each ammeter, and messages for the user.

    Values are read from the ``greenlee``, ``entes`` and ``circutor`` entries
    under ``ammeters:`` in ``config_path``; a default is used for each value
    the file leaves out. If the file does not exist, every default is used and
    a message says so.

    Only the values main.py uses are checked, so a setting it does not use
    (sampling, for example) cannot stop it.

    Raises:
        ConfigError: the file cannot be read or is not valid YAML, a port or
            command it gives cannot be used, or two ammeters share a port.
    """
    messages: List[str] = []
    try:
        config = load_config(str(config_path))
    except FileNotFoundError:
        messages.append(f"No configuration file at {config_path}; using the default ports and commands.")
        config = None
    except yaml.YAMLError as err:
        raise ConfigError(f"{config_path}: not valid YAML: {err}") from err
    except UnicodeDecodeError as err:
        # load_config() reads in the system's default encoding (Q12).
        raise ConfigError(f"{config_path}: use ASCII characters only ({err})") from err
    except OSError as err:
        raise ConfigError(f"{config_path}: cannot be read ({err})") from err

    if config is None:
        config = {}
    if not isinstance(config, dict):
        raise ConfigError(f"{config_path}: expected a mapping of sections at the top level")
    ammeters = config.get("ammeters") or {}
    if not isinstance(ammeters, dict):
        raise ConfigError(f"{config_path}: ammeters: expected a mapping of ammeter names")

    settings: Dict[str, AmmeterSetting] = {}
    for name, default in DEFAULT_SETTINGS.items():
        entry = ammeters.get(name) or {}
        if not isinstance(entry, dict):
            raise ConfigError(f"{config_path}: ammeters.{name}: expected a mapping")

        port = entry.get("port", default.port)
        # bool is a subclass of int in Python, so rule out "port: true" explicitly.
        if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
            raise ConfigError(
                f"{config_path}: ammeters.{name}.port: must be a whole number from 1 to 65535, got {port!r}")

        command = entry.get("command")
        if command is None:
            command_bytes = default.command
        elif isinstance(command, str) and command:
            command_bytes = command.encode("utf-8")
        else:
            raise ConfigError(
                f"{config_path}: ammeters.{name}.command: must be non-empty text, got {command!r}")

        settings[name] = AmmeterSetting(port, command_bytes)

    # Two emulators cannot listen on the same port.
    seen: Dict[int, str] = {}
    for name, setting in settings.items():
        if setting.port in seen:
            raise ConfigError(
                f"{config_path}: ammeters.{seen[setting.port]}.port and ammeters.{name}.port "
                f"are both {setting.port}; each ammeter needs its own port")
        seen[setting.port] = name

    return settings, messages


def run_greenlee_emulator(port: int):
    greenlee = GreenleeAmmeter(port)
    greenlee.start_server()

def run_entes_emulator(port: int):
    entes = EntesAmmeter(port)
    entes.start_server()

def run_circutor_emulator(port: int):
    circutor = CircutorAmmeter(port)
    circutor.start_server()

# The function that starts each ammeter's emulator.
EMULATOR_RUNNERS = {
    "greenlee": run_greenlee_emulator,
    "entes": run_entes_emulator,
    "circutor": run_circutor_emulator,
}


def use_utf8_output() -> None:
    """Write standard output and standard error as UTF-8.

    The Greenlee emulator prints "Ω". On Windows, when output goes to a pipe
    or a file, Python's default encoding is cp1252, which has no "Ω": the
    print fails and stops the emulator's server thread.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def main(argv: Optional[List[str]] = None) -> int:
    """Start the emulators, request one reading from each, and print it.

    Returns the exit code: EXIT_OK, EXIT_FAILED or EXIT_INVALID_INPUT.
    """
    use_utf8_output()
    parser = argparse.ArgumentParser(
        description="Start the three ammeter emulators and request one reading from each.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG_PATH),
                        help="configuration file (default: config/config.yaml)")
    args = parser.parse_args(argv)

    try:
        settings, messages = build_settings(args.config)
    except ConfigError as err:
        print(f"Configuration error: {err}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    for message in messages:
        print(message)

    ports = [setting.port for setting in settings.values()]
    try:
        check_ports_free(HOST, ports)
    except ConfigError as err:
        print(f"Cannot start the emulators: {err}. Stop the other program, or change the "
              f"port under ammeters: in {args.config} (or pass another file with --config).",
              file=sys.stderr)
        return EXIT_INVALID_INPUT

    # Start each ammeter in a separate thread
    for name, setting in settings.items():
        threading.Thread(target=EMULATOR_RUNNERS[name], args=(setting.port,), daemon=True).start()

    # Wait until every emulator accepts connections (replaces a fixed sleep, Q7).
    try:
        wait_until_ready(HOST, ports, READY_TIMEOUT_S)
    except AmmeterError as err:
        print(f"Cannot start the emulators: {err}", file=sys.stderr)
        return EXIT_FAILED

    all_received = True
    for name, setting in settings.items():
        try:
            current = request_current_from_ammeter(setting.port, setting.command)
        except AmmeterError as err:
            print(f"Request to {name} failed: {err}", file=sys.stderr)
            all_received = False
        else:
            print(f"Received current measurement from port {setting.port}: {current} A")

    return EXIT_OK if all_received else EXIT_FAILED


if __name__ == "__main__":
    sys.exit(main())
