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
