"""TcpAmmeter: the unified interface over the supplied client (API-1, ERR-1)."""
import pytest

from src.errors import AmmeterUnreachableError
from src.testing.ammeter import TcpAmmeter
from src.testing.sampler import COMPLETED, take_samples
from src.utils.config import AmmeterSpec, SamplingSettings
from conftest import supplied_emulator


def entes(port: int) -> TcpAmmeter:
    spec = AmmeterSpec("entes", "entes", "Hall effect", "localhost", port,
                       "MEASURE_ENTES -get_data", SamplingSettings(5, 0.25, 20.0))
    return TcpAmmeter.from_spec(spec, timeout_s=1.0)


# Builds a TcpAmmeter from a configuration entry; expects its fields copied, the command as bytes.
def test_from_spec_copies_the_settings():
    ammeter = entes(5001)
    assert (ammeter.name, ammeter.method, ammeter.host, ammeter.port, ammeter.timeout_s) == \
        ("entes", "Hall effect", "localhost", 5001, 1.0)
    assert ammeter.command == b"MEASURE_ENTES -get_data"


# Reads from a port where nothing listens; expects the client's error type with the ammeter's name in front.
def test_errors_name_the_ammeter(free_port):
    with pytest.raises(AmmeterUnreachableError) as caught:
        entes(free_port).read()
    assert str(caught.value).startswith(f"entes (localhost:{free_port}): cannot connect")
    assert isinstance(caught.value.__cause__, AmmeterUnreachableError)


# Samples a real ENTES emulator 5 times at 20 Hz; expects 5 finite readings and status completed.
def test_sampling_a_real_emulator(free_port):
    with supplied_emulator("Entes_Ammeter", "EntesAmmeter", free_port):
        ammeter = entes(free_port)
        result = take_samples(ammeter, SamplingSettings(5, 0.25, 20.0), 3)
    assert result.status == COMPLETED
    assert len(result.samples) == 5
    assert all(isinstance(s.value_a, float) for s in result.samples)
