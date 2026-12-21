"""Shared helpers for the tests of this framework.

Tests never use fixed ports: they ask the operating system for free ones
(test plan, section 1).
"""
import os
import socket
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Generator, List, Optional

import pytest
import yaml

from Ammeters.launcher import wait_until_ready

REPO_ROOT = Path(__file__).resolve().parent.parent


def free_ports(count: int) -> List[int]:
    """Return ``count`` distinct TCP ports that are free on localhost.

    All sockets are held open until every port is chosen, so the operating
    system cannot hand out the same port twice.
    """
    sockets = []
    try:
        for _ in range(count):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.bind(("localhost", 0))
            sockets.append(s)
        return [s.getsockname()[1] for s in sockets]
    finally:
        for s in sockets:
            s.close()


@pytest.fixture
def free_port() -> int:
    """One free TCP port on localhost."""
    return free_ports(1)[0]


def subprocess_env(**extra: str) -> dict:
    """Environment for a child Python process, with ``extra`` variables set."""
    env = dict(os.environ)
    env.update(extra)
    return env


@contextmanager
def supplied_emulator(module: str, class_name: str, port: int) -> Generator[int, None, None]:
    """Run one supplied emulator in a child process, and stop it afterwards.

    The supplied ``start_server()`` loops forever, so a child process is the
    only way to stop it cleanly. Yields the port once it accepts connections.
    """
    code = f"from Ammeters.{module} import {class_name}; {class_name}({port}).start_server()"
    proc = subprocess.Popen(
        [sys.executable, "-c", code], cwd=REPO_ROOT,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        # The Greenlee emulator prints "Ω"; see the UTF-8 fix in main.py.
        env=subprocess_env(PYTHONIOENCODING="utf-8"))
    try:
        wait_until_ready("localhost", [port], timeout=10)
        yield port
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def write_config(directory: Path, ammeters: Optional[dict] = None, text: Optional[str] = None) -> Path:
    """Write a configuration file in ``directory`` and return its path.

    Give either ``text`` (written as is) or ``ammeters`` (the ``ammeters:``
    section; written as YAML).
    """
    path = directory / "config.yaml"
    if text is None:
        text = yaml.safe_dump({"ammeters": ammeters or {}})
    path.write_text(text, encoding="ascii")
    return path


# Commands the supplied emulators answer.
COMMANDS = {
    "greenlee": "MEASURE_GREENLEE -get_measurement",
    "entes": "MEASURE_ENTES -get_data",
    "circutor": "MEASURE_CIRCUTOR -get_measurement",
}


def framework_config(directory: Path, ports: Optional[dict] = None, commands: Optional[dict] = None,
                     **sections) -> Path:
    """Write a configuration for the framework, with a short sampling block, and return its path.

    ``ports`` maps ammeter names to ports (default: the three ammeters on free
    ports), ``commands`` replaces some commands, and ``sections`` replaces
    whole sections of the file. Results go to ``directory``/results. Plots are
    drawn only if ``analysis`` has a ``visualization`` block, because they take time.
    """
    ports = ports or dict(zip(COMMANDS, free_ports(3)))
    data = {
        "testing": {"sampling": {"measurements_count": 5, "sampling_frequency_hz": 50}},
        "ammeters": {name: {"port": port, "command": (commands or {}).get(name, COMMANDS[name])}
                     for name, port in ports.items()},
        "result_management": {"results_dir": str(directory / "results")},
    }
    data.update(sections)
    data["analysis"] = {"visualization": {"enabled": False}, **data.get("analysis", {})}
    # sort_keys=False keeps the ammeters in the order given.
    return write_config(directory, text=yaml.safe_dump(data, sort_keys=False))


@contextmanager
def working_directory(directory: Path) -> Generator[None, None, None]:
    """Run a block in ``directory``, where the logs then go."""
    previous = Path.cwd()
    os.chdir(directory)
    try:
        yield
    finally:
        os.chdir(previous)


@pytest.fixture
def in_tmp_path(tmp_path) -> Generator[Path, None, None]:
    """Run the test in its temporary directory."""
    with working_directory(tmp_path):
        yield tmp_path
