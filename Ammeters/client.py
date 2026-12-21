import math
import socket
import time

from src.errors import (
    AmmeterTimeoutError,
    AmmeterUnreachableError,
    EmptyReplyError,
    InvalidReplyError,
)

# Longest part of an invalid reply quoted in an error message.
_MAX_QUOTED_REPLY = 60


def open_connection(host: str, port: int, timeout: float) -> socket.socket:
    """Open a TCP connection to ``host:port``, trying IPv4 addresses first.

    The supplied emulators listen on IPv4 only. Windows resolves "localhost"
    to the IPv6 address ::1 first, and a refused connection there can take
    about a second, so trying addresses in the resolver's order could use up
    the whole timeout before 127.0.0.1 is tried. ``timeout`` bounds all
    attempts together.

    Raises ``socket.gaierror`` if the host is unknown, otherwise the
    ``OSError`` of the last failed attempt (``socket.timeout`` on timeout).
    """
    deadline = time.monotonic() + timeout
    addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    addresses.sort(key=lambda info: info[0] != socket.AF_INET)  # IPv4 first; sort keeps the rest in order
    last_error: OSError = socket.timeout("timed out")
    for family, sock_type, proto, _, address in addresses:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            break
        sock = socket.socket(family, sock_type, proto)
        try:
            sock.settimeout(remaining)
            sock.connect(address)
            return sock
        except OSError as err:
            sock.close()
            last_error = err
    raise last_error


def request_current_from_ammeter(port: int, command: bytes,
                                 host: str = "localhost",
                                 timeout: float = 1.0) -> float:
    """Request one current reading from an ammeter emulator and return it.

    Connects to ``host:port``, sends ``command``, reads until the emulator
    closes the connection, and parses the reply as a finite number of amperes.

    ``timeout`` bounds the whole exchange, in seconds: connecting, sending and
    waiting for the full reply.

    Raises (all from ``src.errors``, with the host and port in the message):
        AmmeterUnreachableError: nothing accepts the connection, or the host is unknown.
        AmmeterTimeoutError: the full reply did not arrive within ``timeout``.
        EmptyReplyError: the emulator closed the connection without replying,
            for example because it did not recognise the command.
        InvalidReplyError: the reply is not a finite number.
    """
    where = f"{host}:{port}"
    deadline = time.monotonic() + timeout

    try:
        conn = open_connection(host, port, timeout)
    except (socket.gaierror, UnicodeError) as err:
        # UnicodeError: a malformed name, such as "192.168..5".
        raise AmmeterUnreachableError(f"{where}: unknown host ({err})") from err
    except (socket.timeout, OSError) as err:
        # A connection that times out is treated as unreachable too: nothing
        # answered, so no request was ever sent.
        raise AmmeterUnreachableError(f"{where}: cannot connect ({err})") from err

    chunks = []
    with conn:
        try:
            conn.sendall(command)
            # The emulator sends its reply and then closes the connection, so
            # keep reading until recv() returns no data. A single recv() could
            # return only part of the reply.
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise socket.timeout()
                conn.settimeout(remaining)
                chunk = conn.recv(1024)
                if not chunk:
                    break
                chunks.append(chunk)
        except socket.timeout as err:
            raise AmmeterTimeoutError(f"{where}: no reply within {timeout} s") from err
        except ConnectionResetError as err:
            # The emulator dropped the connection instead of closing it
            # cleanly. With no reply received, this is an empty reply.
            if not chunks:
                raise EmptyReplyError(
                    f"{where}: connection reset with no reply to {command!r}") from err
            raise InvalidReplyError(
                f"{where}: connection reset in the middle of the reply") from err
        except OSError as err:
            raise AmmeterUnreachableError(f"{where}: connection failed ({err})") from err

    return _parse_reply(b"".join(chunks), where, command)


def _parse_reply(data: bytes, where: str, command: bytes) -> float:
    """Return the reply as a finite float, or raise a typed error naming ``where``."""
    if not data:
        raise EmptyReplyError(
            f"{where}: connection closed with no reply to {command!r} "
            f"(is the command correct?)")
    quoted = data[:_MAX_QUOTED_REPLY]
    try:
        value = float(data.decode("utf-8").strip())
    except (UnicodeDecodeError, ValueError) as err:
        raise InvalidReplyError(f"{where}: reply is not a number: {quoted!r}") from err
    if not math.isfinite(value):
        raise InvalidReplyError(f"{where}: reply is not a finite number: {quoted!r}")
    return value
