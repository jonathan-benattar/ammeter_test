"""Console output shared by ``main.py`` and the framework's command line."""
import sys


def use_utf8_output() -> None:
    """Write standard output and standard error as UTF-8.

    On Windows, when output goes to a pipe or a file, Python's default
    encoding is cp1252. It lacks characters that are printed here, such as the
    Greenlee emulator's "Ω": the print fails, which in ``main.py`` stops the
    emulator's server thread (design, section 3.3).

    A character that even UTF-8 cannot write is shown as an escape code. Python
    puts such characters in a path it could not decode, and an error message
    that names the path must not itself fail.
    """
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
