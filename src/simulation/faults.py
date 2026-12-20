"""Fault-injecting emulator for testing error handling (BON-7).

``FaultyEmulator`` serves on a port like a supplied emulator and wraps one,
using its command and ``measure_current()``, but answers with a chosen fault.

The supplied ``AmmeterEmulatorBase.start_server()`` is a single endless loop
with no hooks, so this class has its own short server loop instead of
changing the supplied code (CON-1). Unlike the supplied loop, it can be
stopped, so tests can clean up after themselves.

Example::

    with FaultyEmulator(GreenleeAmmeter(0), mode="garbage") as emulator:
        request_current_from_ammeter(emulator.port, emulator.command)  # InvalidReplyError
"""
import random
import socket
import sys
import threading
from typing import Optional, Sequence

from Ammeters.base_ammeter import AmmeterEmulatorBase

# Each mode, and the client error it causes:
#   none          replies like the wrapped emulator      no error
#   empty         closes the connection without reply    EmptyReplyError
#   garbage       replies with text that is not a number InvalidReplyError
#   non_finite    replies nan, inf or -inf               InvalidReplyError
#   delay         replies only after delay_s             AmmeterTimeoutError
#   intermittent  applies one of the faults above to a fraction of requests
FAULT_MODES = ("none", "empty", "garbage", "non_finite", "delay", "intermittent")

# Faults an intermittent emulator chooses from by default.
INTERMITTENT_FAULTS = ("empty", "garbage", "non_finite", "delay")

_GARBAGE_REPLY = b"ERR: sensor fault"
_NON_FINITE_REPLIES = (b"nan", b"inf", b"-inf")

# How often the server loop checks whether it has been asked to stop.
_POLL_INTERVAL_S = 0.1

# Longest wait for a client to send its command, so that a client that
# connects and sends nothing cannot block the server, or stop(), for ever.
_RECEIVE_TIMEOUT_S = 2.0


class FaultyEmulator:
    """Serve a wrapped emulator's command on a TCP port, answering with a fault.

    Args:
        emulator: the supplied emulator to wrap. Only its command and
            ``measure_current()`` are used; its own port is ignored.
        mode: one of ``FAULT_MODES``.
        port: the port to listen on. 0 (the default) lets the operating
            system choose a free port; read it from ``self.port`` after ``start()``.
        host: the address to listen on.
        delay_s: how long the ``delay`` fault waits before replying. Set it
            longer than the client's timeout.
        fault_rate: for ``intermittent``, the fraction of requests, from 0 to 1,
            that get a fault.
        intermittent_faults: for ``intermittent``, the faults to choose from.
        seed: seed of the random generator that drives ``intermittent`` and
            ``non_finite``, so a test can reproduce the same sequence.
    """

    def __init__(self, emulator: AmmeterEmulatorBase, mode: str = "none", port: int = 0,
                 host: str = "localhost", delay_s: float = 2.0, fault_rate: float = 0.3,
                 intermittent_faults: Sequence[str] = INTERMITTENT_FAULTS,
                 seed: Optional[int] = None):
        if mode not in FAULT_MODES:
            raise ValueError(f"unknown fault mode {mode!r}; expected one of {', '.join(FAULT_MODES)}")
        unknown = [f for f in intermittent_faults if f not in INTERMITTENT_FAULTS]
        if unknown or not intermittent_faults:
            raise ValueError(f"intermittent_faults must be chosen from {', '.join(INTERMITTENT_FAULTS)}")
        if not 0.0 <= fault_rate <= 1.0:
            raise ValueError(f"fault_rate must be between 0 and 1, got {fault_rate}")

        self.emulator = emulator
        self.mode = mode
        self.port = port
        self.host = host
        self.delay_s = delay_s
        self.fault_rate = fault_rate
        self.intermittent_faults = tuple(intermittent_faults)
        self._rng = random.Random(seed)
        self._stop = threading.Event()
        self._server: Optional[socket.socket] = None
        self._thread: Optional[threading.Thread] = None

    @property
    def command(self) -> bytes:
        """The command the wrapped emulator answers."""
        return self.emulator.get_current_command

    def start(self) -> "FaultyEmulator":
        """Start listening and serve requests in a background thread.

        The socket is listening when this returns, so a client can connect at once.
        """
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # Same reasoning as in AmmeterEmulatorBase.start_server() (Q7).
        if sys.platform != "win32":
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            server.bind((self.host, self.port))
            server.listen()
        except OSError:
            server.close()
            raise
        server.settimeout(_POLL_INTERVAL_S)
        self._server = server
        self.port = server.getsockname()[1]
        self._thread = threading.Thread(target=self._serve, name=f"FaultyEmulator:{self.port}",
                                        daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        """Stop serving and close the port. Waits for the server thread to end."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        if self._server is not None:
            self._server.close()
            self._server = None

    def __enter__(self) -> "FaultyEmulator":
        return self.start()

    def __exit__(self, *exc_info) -> None:
        self.stop()

    def _serve(self) -> None:
        """Accept and answer one connection at a time until stopped."""
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                return  # the socket was closed
            with conn:
                try:
                    self._handle(conn)
                except OSError:
                    pass  # the client went away; carry on serving

    def _handle(self, conn: socket.socket) -> None:
        """Answer one request according to the fault mode."""
        conn.settimeout(_RECEIVE_TIMEOUT_S)  # socket.timeout is an OSError: _serve() carries on
        data = conn.recv(1024)
        if data != self.command:
            return  # like the supplied emulators: no reply to anything else

        fault = self.mode
        if fault == "intermittent":
            fault = (self._rng.choice(self.intermittent_faults)
                     if self._rng.random() < self.fault_rate else "none")

        if fault == "empty":
            return
        if fault == "garbage":
            conn.sendall(_GARBAGE_REPLY)
        elif fault == "non_finite":
            conn.sendall(self._rng.choice(_NON_FINITE_REPLIES))
        else:
            if fault == "delay" and self._stop.wait(self.delay_s):
                return  # stopped while waiting
            conn.sendall(str(self.emulator.measure_current()).encode("utf-8"))
