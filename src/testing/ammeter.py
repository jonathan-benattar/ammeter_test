"""The unified ammeter interface (API-1; design, section 3.2).

The framework sees every ammeter through the small ``Ammeter`` protocol: a
name, a measurement method, and ``read()``. ``TcpAmmeter`` implements it for
ammeters that speak the emulators' TCP protocol, using the supplied client.
A device with another protocol (serial, HTTP) needs another class with the same
three members, created in ``AmmeterTestFramework`` in place of ``TcpAmmeter``.
"""
from typing import Protocol

from Ammeters.client import request_current_from_ammeter
from src.errors import AmmeterError
from src.utils.config import AmmeterSpec


class Ammeter(Protocol):
    """Anything the sampler can take readings from."""
    name: str      # for example "greenlee"
    method: str    # for example "Ohm's law"

    def read(self) -> float:
        """Return one reading in amperes, or raise ``AmmeterError``."""
        ...


class TcpAmmeter:
    """An ammeter reached over TCP: connect, send the command, read the reply."""

    def __init__(self, name: str, method: str, host: str, port: int, command: bytes,
                 timeout_s: float):
        self.name = name
        self.method = method
        self.host = host
        self.port = port
        self.command = command
        self.timeout_s = timeout_s

    @classmethod
    def from_spec(cls, spec: AmmeterSpec, timeout_s: float) -> "TcpAmmeter":
        """Build the ammeter described by one entry of the configuration."""
        return cls(spec.name, spec.method, spec.host, spec.port, spec.command_bytes, timeout_s)

    def read(self) -> float:
        """Take one reading.

        Raises the client's ``AmmeterError`` subclass, with the ammeter's name
        added in front of the message, for example
        ``greenlee (localhost:5000): no reply within 1.0 s``.
        """
        try:
            return request_current_from_ammeter(self.port, self.command, self.host,
                                                self.timeout_s)
        except AmmeterError as err:
            raise type(err)(self._with_name(str(err))) from err

    def _with_name(self, message: str) -> str:
        # The client's messages start with "host:port: ". Put the name first
        # and the address in brackets after it.
        where = f"{self.host}:{self.port}"
        if message.startswith(f"{where}: "):
            return f"{self.name} ({where}): {message[len(where) + 2:]}"
        return f"{self.name} ({where}): {message}"

    def __repr__(self) -> str:
        return f"TcpAmmeter({self.name!r}, {self.host}:{self.port})"
