"""Exceptions raised by the ammeter testing framework (ERR-1).

Every error derives from ``AmmeterTestError``, so a caller can catch all of
them in one place, or catch each kind separately:

    AmmeterTestError
    +-- ConfigError
    +-- AmmeterError
    |   +-- AmmeterUnreachableError    connection refused, host unknown
    |   +-- AmmeterTimeoutError        no reply within the request timeout
    |   +-- EmptyReplyError            connection closed with no data
    |   +-- InvalidReplyError          not a number, or nan or inf
    +-- ResultStoreError               cannot save or load a run, or save a comparison

Each message names the ammeter, port, setting or file involved, and says what
was expected.
"""


class AmmeterTestError(Exception):
    """Base class of every error raised by the framework."""


class ConfigError(AmmeterTestError):
    """The configuration is missing, invalid, or cannot be used.

    Also raised when a port the emulators need is already in use, and when the
    runs given cannot be compared: fewer than two, or the same run twice.
    """


class AmmeterError(AmmeterTestError):
    """A reading could not be taken from an ammeter."""


class AmmeterUnreachableError(AmmeterError):
    """No connection could be made: nothing listens on the port, or the host is unknown."""


class AmmeterTimeoutError(AmmeterError):
    """The ammeter did not reply within the request timeout."""


class EmptyReplyError(AmmeterError):
    """The ammeter closed the connection without sending any data."""


class InvalidReplyError(AmmeterError):
    """The reply is not a finite number."""


class ResultStoreError(AmmeterTestError):
    """A run could not be saved or loaded, or a comparison could not be saved."""
