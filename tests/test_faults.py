"""The fault-injecting emulator itself (BON-7).

The client errors each mode causes are checked in test_client.py.
"""
from collections import Counter

import pytest

from Ammeters.Entes_Ammeter import EntesAmmeter
from Ammeters.client import request_current_from_ammeter
from src.errors import AmmeterError
from src.simulation.faults import FaultyEmulator


def _outcomes(seed, requests=40):
    """Error type name, or "ok", for each request to an intermittent emulator."""
    outcomes = []
    with FaultyEmulator(EntesAmmeter(0), mode="intermittent", fault_rate=0.3, seed=seed,
                        intermittent_faults=("empty", "garbage", "non_finite")) as emulator:
        for _ in range(requests):
            try:
                request_current_from_ammeter(emulator.port, emulator.command)
                outcomes.append("ok")
            except AmmeterError as err:
                outcomes.append(type(err).__name__)
    return outcomes


# Runs 40 requests twice with the same seed; expects the same mix of readings and errors both times.
def test_intermittent_is_reproducible_with_a_seed():
    first = _outcomes(seed=7)
    assert first == _outcomes(seed=7)
    counts = Counter(first)
    # About 30% of 40 requests fail; the rest succeed.
    assert 0 < counts["ok"] < 40
    assert set(counts) <= {"ok", "EmptyReplyError", "InvalidReplyError"}


# Stops a faulty emulator and starts another on the same port; expects it to serve a reading at once.
def test_stop_releases_the_port():
    emulator = FaultyEmulator(EntesAmmeter(0)).start()
    port = emulator.port
    emulator.stop()
    # The same port can be served again at once.
    with FaultyEmulator(EntesAmmeter(0), port=port) as again:
        assert request_current_from_ammeter(again.port, again.command) > 0


# Creates faulty emulators with bad settings; expects ValueError for each.
@pytest.mark.parametrize("kwargs", [
    {"mode": "explode"},
    {"mode": "intermittent", "fault_rate": 1.5},
    {"mode": "intermittent", "intermittent_faults": ("none",)},
])
def test_invalid_arguments_are_rejected(kwargs):
    with pytest.raises(ValueError):
        FaultyEmulator(EntesAmmeter(0), **kwargs)
