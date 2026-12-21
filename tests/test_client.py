"""The supplied client, fixed (D11), against working and faulty emulators.

Covers T-ERR-1, T-ERR-1b and T-ERR-2 to T-ERR-4 (ERR-1, BON-7).
"""
import math
import socket
import threading
import time
from contextlib import contextmanager
from typing import Callable, Generator

import pytest

from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.Greenlee_Ammeter import GreenleeAmmeter
from Ammeters.client import request_current_from_ammeter
from conftest import supplied_emulator
from src.errors import (
    AmmeterError,
    AmmeterTimeoutError,
    AmmeterUnreachableError,
    EmptyReplyError,
    InvalidReplyError,
)
from src.simulation.faults import FaultyEmulator


@contextmanager
def scripted_server(script: Callable[[socket.socket, threading.Event], None]) -> Generator[int, None, None]:
    """Serve one connection on a free port, replying with ``script``.

    The server reads the command, then calls ``script(conn, stop)``, which
    sends the reply as the test needs it; ``stop`` is set when the test ends.
    Yields the port.
    """
    server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server.bind(("127.0.0.1", 0))
    server.listen()
    stop = threading.Event()

    def serve():
        conn, _ = server.accept()
        with conn:
            conn.recv(1024)
            try:
                script(conn, stop)
            except OSError:
                pass  # the client gave up and closed the connection

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield server.getsockname()[1]
    finally:
        stop.set()
        thread.join(timeout=5)
        server.close()


# Asks for a reading on a port where nothing listens; expects an unreachable error naming host:port.
def test_err_1_no_server_on_port(free_port):
    """T-ERR-1: nothing listens on the port."""
    with pytest.raises(AmmeterUnreachableError) as caught:
        request_current_from_ammeter(free_port, b"MEASURE_GREENLEE -get_measurement")
    assert f"localhost:{free_port}" in str(caught.value)


# Asks for a reading from a host name that does not exist; expects an unreachable error naming host:port.
def test_err_1_unknown_host(free_port):
    """An unknown host is reported as unreachable too."""
    with pytest.raises(AmmeterUnreachableError) as caught:
        request_current_from_ammeter(free_port, b"X", host="no-such-host.invalid")
    assert f"no-such-host.invalid:{free_port}" in str(caught.value)


# Requests from a malformed host name, a likely typing mistake; expects AmmeterUnreachableError naming it.
def test_err_1_malformed_host():
    with pytest.raises(AmmeterUnreachableError, match=r"192\.168\.\.5:5000: unknown host"):
        request_current_from_ammeter(5000, b"MEASURE", host="192.168..5")


# Starts the real Greenlee emulator and calls the client as the supplied code does; expects a float in range.
def test_err_1b_supplied_call_style(free_port):
    """T-ERR-1b: request_current_from_ammeter(port, command), with no timeout,
    against a real supplied emulator, returns the reading as a float."""
    with supplied_emulator("Greenlee_Ammeter", "GreenleeAmmeter", free_port):
        value = request_current_from_ammeter(free_port, b"MEASURE_GREENLEE -get_measurement")
    assert isinstance(value, float)
    assert math.isfinite(value)
    # The emulator's range: 1-10 V over 0.1-100 ohm.
    assert 0.01 <= value <= 100


# Sends a command the ENTES emulator does not know; expects an empty-reply error naming host:port.
def test_wrong_command_gives_empty_reply(free_port):
    """A command the emulator does not recognise gets no reply."""
    with supplied_emulator("Entes_Ammeter", "EntesAmmeter", free_port):
        with pytest.raises(EmptyReplyError) as caught:
            request_current_from_ammeter(free_port, b"MEASURE_ENTES")
    assert f"localhost:{free_port}" in str(caught.value)


# Wraps the ENTES emulator in a faulty emulator with no fault; expects a normal reading.
def test_fault_mode_none_returns_reading():
    """With no fault, the faulty emulator behaves like the one it wraps."""
    with FaultyEmulator(EntesAmmeter(0), mode="none") as emulator:
        value = request_current_from_ammeter(emulator.port, emulator.command)
    # The ENTES emulator's range: 0.01-0.1 T times 500-2000.
    assert 5 <= value <= 200


# Uses a faulty emulator that closes without replying; expects an empty-reply error naming host:port.
def test_err_2_empty_reply():
    """T-ERR-2: fault mode empty."""
    with FaultyEmulator(GreenleeAmmeter(0), mode="empty") as emulator:
        with pytest.raises(EmptyReplyError) as caught:
            request_current_from_ammeter(emulator.port, emulator.command)
    assert f"localhost:{emulator.port}" in str(caught.value)


# Uses a faulty emulator that sends text or nan/inf; expects an invalid-reply error on every request.
@pytest.mark.parametrize("mode", ["garbage", "non_finite"])
def test_err_3_invalid_reply(mode):
    """T-ERR-3: fault modes garbage and non_finite."""
    with FaultyEmulator(GreenleeAmmeter(0), mode=mode, seed=1) as emulator:
        # non_finite picks nan, inf or -inf at random: try several requests.
        for _ in range(5):
            with pytest.raises(InvalidReplyError) as caught:
                request_current_from_ammeter(emulator.port, emulator.command)
            assert f"localhost:{emulator.port}" in str(caught.value)


# Uses a faulty emulator that replies after 5 s with a 0.2 s timeout; expects a timeout error after about 0.2 s.
def test_err_4_timeout():
    """T-ERR-4: fault mode delay with a 0.2 s timeout fails within about 0.2 s."""
    with FaultyEmulator(GreenleeAmmeter(0), mode="delay", delay_s=5.0) as emulator:
        start = time.monotonic()
        with pytest.raises(AmmeterTimeoutError) as caught:
            request_current_from_ammeter(emulator.port, emulator.command, timeout=0.2)
        elapsed = time.monotonic() - start
    assert 0.19 <= elapsed < 0.7
    assert f"localhost:{emulator.port}" in str(caught.value)
    assert "0.2 s" in str(caught.value)


# A server sends "12." and, after a pause, "5"; expects the client to read both parts and return 12.5.
def test_reply_in_several_parts_is_read_whole():
    """D11: one recv() can return only part of the reply, so the client reads
    until the emulator closes the connection."""
    def send_in_two_parts(conn, stop):
        conn.sendall(b"12.")
        time.sleep(0.2)  # long enough for the client to receive "12." on its own
        conn.sendall(b"5")

    with scripted_server(send_in_two_parts) as port:
        assert request_current_from_ammeter(port, b"X") == 12.5


# A server sends one digit every 0.1 s and never finishes; expects a timeout error after about 0.3 s.
def test_timeout_covers_the_whole_reply():
    """The timeout bounds the whole exchange. A timeout on each recv() alone
    would never expire here, because some data arrives every 0.1 s."""
    def trickle(conn, stop):
        # 20 digits over 2 s, then close: a client without an overall deadline
        # returns 11111111111111111111.0 instead of failing, and does not hang.
        for _ in range(20):
            if stop.wait(0.1):
                return
            conn.sendall(b"1")

    with scripted_server(trickle) as port:
        start = time.monotonic()
        with pytest.raises(AmmeterTimeoutError) as caught:
            request_current_from_ammeter(port, b"X", timeout=0.3)
        elapsed = time.monotonic() - start
    assert 0.29 <= elapsed < 0.8
    assert f"localhost:{port}" in str(caught.value)


# Checks that every reading error is a subclass of AmmeterError.
def test_errors_share_one_base_class():
    """ERR-1: a caller can catch every reading error in one place."""
    for error in (AmmeterUnreachableError, AmmeterTimeoutError, EmptyReplyError, InvalidReplyError):
        assert issubclass(error, AmmeterError)


# Fakes a lookup that returns IPv6 first; checks the client connects to the IPv4 address only.
def test_open_connection_tries_ipv4_first(monkeypatch, free_port):
    """Windows resolves "localhost" to ::1 first, but the emulators listen on
    IPv4 only; trying ::1 first could use up the whole timeout there."""
    from Ammeters.client import open_connection
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", free_port))
        listener.listen()

        def ipv6_first(host, port, *args, **kwargs):
            return [(socket.AF_INET6, socket.SOCK_STREAM, 6, "", ("::1", port, 0, 0)),
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port))]

        attempts = []

        class RecordingSocket(socket.socket):
            def connect(self, address):
                attempts.append(address[0])
                return super().connect(address)

        monkeypatch.setattr(socket, "getaddrinfo", ipv6_first)
        monkeypatch.setattr(socket, "socket", RecordingSocket)
        with open_connection("localhost", free_port, timeout=1.0):
            pass
    assert attempts == ["127.0.0.1"]
