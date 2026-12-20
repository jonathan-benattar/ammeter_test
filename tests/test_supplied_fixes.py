"""Smaller fixes to the supplied code (CON-1)."""
import logging
import uuid
from pathlib import Path

from Ammeters.Circutor_Ammeter import CircutorAmmeter


# Imports the supplied test framework module; expects no error.
def test_framework_module_imports():
    """The supplied module used Dict without importing it."""
    from src.testing.test_framework import AmmeterTestFramework
    assert callable(AmmeterTestFramework.run_test)


# Checks that the CIRCUTOR emulator expects the documented command.
def test_circutor_answers_the_documented_command():
    """Q2: no extra "-current"."""
    assert CircutorAmmeter(0).get_current_command == b"MEASURE_CIRCUTOR -get_measurement"


# Creates the same logger twice and logs a line; expects one log file with the line once and no debug lines.
def test_logger_writes_its_file_once(monkeypatch, tmp_path):
    """The supplied logger attached no handler, so nothing was written.

    Creating the same logger twice must not write every line twice.
    """
    from src.utils.logger import TestLogger
    monkeypatch.chdir(tmp_path)  # the logger writes under results/logs in the current directory
    name = f"unit_{uuid.uuid4().hex[:8]}"
    logger = TestLogger(name)
    TestLogger(name).info("reading 0.5 Ω")
    logger.debug("hidden at INFO")
    try:
        files = list(Path("results/logs").glob(f"*_{name}.log"))
        assert len(files) == 1
        text = files[0].read_text(encoding="utf-8")
        assert text.count("reading 0.5 Ω") == 1
        assert "hidden at INFO" not in text
    finally:
        for handler in list(logger.logger.handlers):
            handler.close()
            logger.logger.removeHandler(handler)


# Creates a logger at DEBUG level; expects its level to be DEBUG.
def test_logger_level_argument(monkeypatch, tmp_path):
    from src.utils.logger import TestLogger
    monkeypatch.chdir(tmp_path)
    logger = TestLogger(f"unit_{uuid.uuid4().hex[:8]}", level="DEBUG")
    try:
        assert logger.logger.level == logging.DEBUG
    finally:
        for handler in list(logger.logger.handlers):
            handler.close()
            logger.logger.removeHandler(handler)
