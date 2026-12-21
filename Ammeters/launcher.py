"""Helpers for starting the ammeter emulators safely.

Used by ``main.py`` and by the framework:

- ``EMULATOR_CLASSES`` maps each ammeter ``type`` in the configuration to the
  emulator that serves it.
- ``check_ports_free`` stops a start-up that would clash with another program.
- ``wait_until_ready`` replaces the fixed sleep in the supplied ``main.py`` (Q7).
- ``EmulatorProcess`` runs the emulators in a child process (D1). Only the
  framework uses it; ``main.py`` runs them in its own threads, as supplied.
"""
import multiprocessing
import os
import signal
import sys
import threading
import time
from datetime import datetime, timezone
from multiprocessing.connection import Connection
from pathlib import Path
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Type

from Ammeters.Circutor_Ammeter import CircutorAmmeter
from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.Greenlee_Ammeter import GreenleeAmmeter
from Ammeters.base_ammeter import AmmeterEmulatorBase
from Ammeters.client import open_connection
from src.errors import AmmeterUnreachableError, ConfigError
from src.simulation.faults import FaultyEmulator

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

# How long the emulator process may take to end by itself before it is killed.
_STOP_TIMEOUT_S = 5.0

# Seed of the simulated faults, so that a demonstration can be repeated. With this
# one, "intermittent" gives every kind of fault within 50 samples, the first
# of them at once, and never three in a row, which would stop a run with the
# default settings.
_FAULT_SEED = 1

# The emulators always listen here.
EMULATOR_HOST = "localhost"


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


def wait_until_ready(host: str, ports: Iterable[int], timeout: float,
                     still_running: Callable[[], bool] = lambda: True) -> None:
    """Wait until every port in ``ports`` accepts connections on ``host``.

    Returns as soon as all are ready. Raises ``AmmeterUnreachableError``,
    naming the ports that are not ready, if ``timeout`` seconds pass first, or
    as soon as ``still_running``, which says whether the program that serves
    them is still there, returns False.
    """
    pending: List[int] = list(ports)
    deadline = time.monotonic() + timeout
    while True:
        pending = [port for port in pending if not _accepts_connection(host, port)]
        if not pending:
            return
        listed = ", ".join(str(port) for port in pending)
        if not still_running():
            raise AmmeterUnreachableError(
                f"emulators not ready on {host} port(s) {listed}: their process has ended")
        if time.monotonic() >= deadline:
            raise AmmeterUnreachableError(
                f"emulators not ready on {host} port(s) {listed} after {timeout} s")
        time.sleep(_RETRY_INTERVAL_S)


class EmulatorProcess:
    """Runs emulators in a child process, one thread each (D1).

    The emulators print several lines for every reading. In a child process,
    that output goes to a log file instead of burying the report, and the
    framework reaches them only over TCP, like real ammeters.

    ``emulators`` lists the type (a key of ``EMULATOR_CLASSES``) and port of
    each one. Their output is added to the end of ``log_path``, as UTF-8.

    ``fault``, a mode of ``FaultyEmulator``, makes every one of them answer
    with that fault (BON-7). ``delay_s`` is how long the ``delay`` fault waits;
    it must be longer than the client's timeout.
    """

    def __init__(self, emulators: Sequence[Tuple[str, int]], log_path: Path,
                 fault: Optional[str] = None, delay_s: float = 2.0):
        self.emulators = list(emulators)
        self.log_path = Path(log_path).absolute()
        self.fault = fault
        self.delay_s = delay_s
        self._process: Optional[multiprocessing.process.BaseProcess] = None
        self._connection: Optional[Connection] = None

    def start(self, ready_timeout_s: float) -> None:
        """Start the emulators, and return once they all accept connections.

        Raises ``ConfigError`` if a port is already in use,
        ``AmmeterUnreachableError`` if they are not ready in time or end early, and
        ``OSError`` if the log file cannot be written.
        """
        ports = [port for _, port in self.emulators]
        check_ports_free(EMULATOR_HOST, ports)
        # The child writes the log, but could not report a failure to open it.
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_path.open("a").close()

        # "spawn" starts a new Python on every system. The default on some
        # systems, "fork", copies this process, which is unsafe if it has threads.
        context = multiprocessing.get_context("spawn")
        self._connection, child_connection = context.Pipe()
        # daemon: a program that ends without calling stop() ends this process
        # too. Otherwise Python would wait for it on exit, forever.
        self._process = context.Process(
            target=_serve_emulators,
            args=(self.emulators, self.log_path, child_connection, self.fault, self.delay_s),
            name="ammeter-emulators", daemon=True)
        try:
            self._process.start()
            child_connection.close()   # the child has its own copy
            wait_until_ready(EMULATOR_HOST, ports, ready_timeout_s, self._process.is_alive)
        except AmmeterUnreachableError as err:
            ended = self._process.exitcode is not None
            self.stop()
            # Until the child opens the log, its errors go to the console. The
            # likeliest is a script without the check: it starts everything
            # again in the child, which Python stops with an error.
            hint = ("; the cause is on the console or in" if ended else "; see")
            advice = (". If a script started the framework, it must do so under: "
                      "if __name__ == \"__main__\"" if ended else "")
            raise AmmeterUnreachableError(f"{err}{hint} {self.log_path}{advice}") from err
        except BaseException:   # including Ctrl+C
            self.stop()
            raise

    def stop(self) -> None:
        """Stop the emulators and wait until the process has ended."""
        if self._connection is not None:
            self._connection.close()   # tells the child to end
            self._connection = None
        if self._process is not None:
            if self._process.pid is not None:   # None: it never started
                self._process.join(_STOP_TIMEOUT_S)
                if self._process.is_alive():
                    self._process.kill()   # it has nothing to clean up
                    self._process.join()
            self._process = None


def _serve_emulators(emulators: List[Tuple[str, int]], log_path: Path,
                     connection: Connection, fault: Optional[str], delay_s: float) -> None:
    """Run in the child process: serve the emulators until the parent closes ``connection``."""
    # Ctrl+C reaches this process too. Leave it to the parent, which may still
    # be using the emulators, to decide when they stop.
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    # UTF-8, because the Greenlee emulator prints "Ω" (design, section 3.3).
    # Line buffered, so the log is complete whenever it is read.
    sys.stdout = sys.stderr = open(log_path, "a", encoding="utf-8",
                                   errors="backslashreplace", buffering=1)
    print(f"--- Emulators started at {datetime.now(timezone.utc).isoformat()}"
          + (f", simulating the fault: {fault}" if fault is not None else ""))
    for kind, port in emulators:
        emulator = EMULATOR_CLASSES[kind](port)
        if fault is None:
            threading.Thread(target=emulator.start_server, daemon=True).start()
        else:
            FaultyEmulator(emulator, fault, port, EMULATOR_HOST, delay_s, seed=_FAULT_SEED).start()
    try:
        # The parent never sends anything. This ends when the parent closes
        # its side or dies, even if it is killed, so the emulators are never
        # left running with their ports taken.
        connection.recv()
    except (EOFError, OSError):
        pass
    # The emulator threads never end. Leave without Python's normal shutdown,
    # which can crash if one of them is printing at that moment.
    sys.stdout.flush()
    os._exit(0)
