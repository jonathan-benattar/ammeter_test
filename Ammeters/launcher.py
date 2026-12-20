"""Helpers for starting the ammeter emulators safely.

Used by ``main.py`` and, from milestone M4, by the framework, before and after
they start the emulators:

- ``EMULATOR_CLASSES`` maps each ammeter ``type`` in the configuration to the
  emulator that serves it.
- ``check_ports_free`` stops a start-up that would clash with another program.
- ``wait_until_ready`` replaces the fixed sleep in the supplied ``main.py`` (Q7).
"""
import time
from typing import Dict, Iterable, List, Type

from Ammeters.Circutor_Ammeter import CircutorAmmeter
from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.Greenlee_Ammeter import GreenleeAmmeter
from Ammeters.base_ammeter import AmmeterEmulatorBase
from Ammeters.client import open_connection
from src.errors import AmmeterUnreachableError, ConfigError

# The kinds of ammeter the framework can start, by the ``type`` given in
# config.yaml. A new kind of emulator needs one line here (design, section 8).
EMULATOR_CLASSES: Dict[str, Type[AmmeterEmulatorBase]] = {
    "greenlee": GreenleeAmmeter,
    "entes": EntesAmmeter,
    "circutor": CircutorAmmeter,
}

# How long one connection attempt may take. On localhost a listening port
# answers at once, so this only matters when nothing listens.
_PROBE_TIMEOUT_S = 0.2

# Pause between rounds of attempts in wait_until_ready.
_RETRY_INTERVAL_S = 0.05


def _accepts_connection(host: str, port: int) -> bool:
    """Return True if something accepts a TCP connection on ``host:port``.

    The probe sends nothing and closes at once. An emulator reads no command
    from it, so it closes the connection without taking a measurement.
    """
    try:
        with open_connection(host, port, _PROBE_TIMEOUT_S):
            return True
    except OSError:
        return False


def check_ports_free(host: str, ports: Iterable[int]) -> None:
    """Raise ``ConfigError`` if any of ``ports`` already accepts connections on ``host``.

    Called before starting the emulators. Without this check, an emulator
    could fail to start (or, on macOS, start beside the other program), and
    ``wait_until_ready`` would then succeed against the other program, so the
    readings would come from the wrong place. The message names every port in
    use; the caller adds how to resolve it.
    """
    busy = [port for port in ports if _accepts_connection(host, port)]
    if busy:
        listed = ", ".join(str(port) for port in busy)
        noun = "port" if len(busy) == 1 else "ports"
        raise ConfigError(f"{noun} {listed} on {host} already in use by another program")


def wait_until_ready(host: str, ports: Iterable[int], timeout: float) -> None:
    """Wait until every port in ``ports`` accepts connections on ``host``.

    Returns as soon as all are ready. Raises ``AmmeterUnreachableError``,
    naming the ports that are not ready, if ``timeout`` seconds pass first.
    """
    pending: List[int] = list(ports)
    deadline = time.monotonic() + timeout
    while True:
        pending = [port for port in pending if not _accepts_connection(host, port)]
        if not pending:
            return
        if time.monotonic() >= deadline:
            listed = ", ".join(str(port) for port in pending)
            raise AmmeterUnreachableError(
                f"emulators not ready on {host} port(s) {listed} after {timeout} s")
        time.sleep(_RETRY_INTERVAL_S)
