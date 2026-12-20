"""check_ports_free and wait_until_ready (Q7; part of T-ERR-7)."""
import socket
import threading
import time

import pytest

from Ammeters.launcher import check_ports_free, wait_until_ready
from conftest import free_ports
from src.errors import AmmeterUnreachableError, ConfigError


def _listen(port):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("localhost", port))
    s.listen()
    return s


# Checks three free ports; expects no error.
def test_check_ports_free_accepts_free_ports():
    check_ports_free("localhost", free_ports(3))


# Occupies two of three ports; expects an error naming both busy ports and not the free one.
def test_check_ports_free_names_every_busy_port():
    free, busy_a, busy_b = free_ports(3)
    with _listen(busy_a), _listen(busy_b):
        with pytest.raises(ConfigError) as caught:
            check_ports_free("localhost", [free, busy_a, busy_b])
    message = str(caught.value)
    assert str(busy_a) in message and str(busy_b) in message
    assert str(free) not in message


# Opens two ports after 0.3 s; expects the wait to return soon after, well before its timeout.
def test_wait_until_ready_returns_once_ports_listen():
    port_a, port_b = free_ports(2)
    sockets = []

    def start_late():
        time.sleep(0.3)
        sockets.extend([_listen(port_a), _listen(port_b)])

    thread = threading.Thread(target=start_late)
    thread.start()
    try:
        start = time.monotonic()
        wait_until_ready("localhost", [port_a, port_b], timeout=5)
        assert time.monotonic() - start < 3
    finally:
        thread.join()
        for s in sockets:
            s.close()


# Leaves one of two ports closed; expects a timeout error naming only the closed port.
def test_wait_until_ready_times_out_naming_the_port():
    ready, never = free_ports(2)
    with _listen(ready):
        start = time.monotonic()
        with pytest.raises(AmmeterUnreachableError) as caught:
            wait_until_ready("localhost", [ready, never], timeout=0.5)
        assert time.monotonic() - start < 3
    assert str(never) in str(caught.value)
    assert str(ready) not in str(caught.value)
