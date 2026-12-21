"""load_settings(): T-CFG-1 to T-CFG-4 (SAMP-1 to SAMP-3, the configuration part of ERR-1, BON-8).

An unknown ammeter name and the command-line options themselves are checked in
test_framework.py and test_cli.py.
"""
import copy
import math
import pickle

import pytest
import yaml

from Ammeters.launcher import EMULATOR_CLASSES
from conftest import write_config
from src.errors import ConfigError
from src.utils.config import REPO_ROOT, SamplingSettings, load_settings, sampling_override

GREENLEE = {"port": 5000, "command": "MEASURE_GREENLEE -get_measurement"}

# A small valid configuration; each test changes what it checks.
BASE = {
    "testing": {"sampling": {"measurements_count": 50, "sampling_frequency_hz": 10}},
    "ammeters": {"greenlee": dict(GREENLEE)},
}


def config(**sections):
    """BASE with the given top-level sections replaced."""
    data = copy.deepcopy(BASE)
    data.update(sections)
    return data


def sampling(**values):
    """A configuration whose global sampling block is exactly ``values``."""
    return config(testing={"sampling": values})


def load(tmp_path, data):
    """Write ``data`` as config.yaml in ``tmp_path`` and load it."""
    # sort_keys=False keeps the ammeters in the order given.
    return load_settings(write_config(tmp_path, text=yaml.safe_dump(data, sort_keys=False)))


def problems(tmp_path, data) -> str:
    """Load ``data``, expecting a ConfigError; return its message."""
    with pytest.raises(ConfigError) as caught:
        load(tmp_path, data)
    return str(caught.value)


# ---------------------------------------------------------------- T-CFG-1 ---

# Sets each pair of count, duration and frequency; expects the third value worked out.
@pytest.mark.parametrize("given, expected", [
    ({"measurements_count": 50, "sampling_frequency_hz": 10}, SamplingSettings(50, 5.0, 10.0)),
    ({"measurements_count": 50, "total_duration_seconds": 5}, SamplingSettings(50, 5.0, 10.0)),
    ({"total_duration_seconds": 5, "sampling_frequency_hz": 10}, SamplingSettings(50, 5.0, 10.0)),
    ({"measurements_count": 4, "total_duration_seconds": 2}, SamplingSettings(4, 2.0, 2.0)),
])
def test_any_two_sampling_values_resolve_the_third(tmp_path, given, expected):
    assert load(tmp_path, sampling(**given)).sampling == expected


# Sets all three values in agreement, once exactly and once within rounding error; expects both accepted.
@pytest.mark.parametrize("count, duration, frequency", [(50, 5, 10), (3, 0.3, 10)])
def test_three_agreeing_values_are_accepted(tmp_path, count, duration, frequency):
    settings = load(tmp_path, sampling(measurements_count=count, total_duration_seconds=duration,
                                       sampling_frequency_hz=frequency))
    assert settings.sampling.count == count


# Sets 2.5 s at 3 Hz; expects 7 samples over 2.333 s and a warning giving the actual duration (Q9).
def test_count_from_duration_and_frequency_is_rounded_down_with_a_warning(tmp_path):
    settings = load(tmp_path, sampling(total_duration_seconds=2.5, sampling_frequency_hz=3))
    assert settings.sampling.count == 7
    assert math.isclose(settings.sampling.duration_s, 7 / 3)
    expected = "2.5 s at 3 Hz gives 7.5 samples; taking 7 samples, 2.333 s"
    assert any(expected in w for w in settings.warnings)


# Sets 0.3 s at 10 Hz, which is 2.9999999999999996 in floating point; expects 3 samples and no warning.
def test_product_within_tolerance_of_a_whole_number_is_not_rounded_down(tmp_path):
    settings = load(tmp_path, sampling(total_duration_seconds=0.3, sampling_frequency_hz=10))
    assert settings.sampling.count == 3
    assert settings.warnings == ()


# --------------------------------------------------------------- T-CFG-2 ---

# Loads each invalid configuration; expects ConfigError naming the setting.
@pytest.mark.parametrize("data, expected", [
    # Fewer than two sampling values (Q6).
    (sampling(measurements_count=50), "testing.sampling: set at least two"),
    (sampling(), "got none"),
    (config(testing={}), "testing.sampling: set at least two"),
    # All three set and disagreeing (Q3).
    (sampling(measurements_count=40, total_duration_seconds=5, sampling_frequency_hz=10),
     "disagree"),
    # Count below 2, given or after rounding down.
    (sampling(measurements_count=1, sampling_frequency_hz=10),
     "testing.sampling.measurements_count: must be a whole number of at least 2"),
    (sampling(total_duration_seconds=0.19, sampling_frequency_hz=10),
     "gives 1 sample(s); at least 2 are needed"),
    # Zero, negative, nan, infinite, text, true/false and fractional values.
    (sampling(measurements_count=50, sampling_frequency_hz=0),
     "testing.sampling.sampling_frequency_hz: must be a positive number, got 0"),
    (sampling(measurements_count=50, sampling_frequency_hz=-5),
     "testing.sampling.sampling_frequency_hz: must be a positive number, got -5"),
    (sampling(measurements_count=50, sampling_frequency_hz=float("nan")),
     "testing.sampling.sampling_frequency_hz: must be a positive number, got nan"),
    (sampling(measurements_count=50, total_duration_seconds=float("inf")),
     "testing.sampling.total_duration_seconds: must be a positive number, got inf"),
    (sampling(measurements_count=50, total_duration_seconds="five"),
     "testing.sampling.total_duration_seconds: must be a positive number, got 'five'"),
    (sampling(measurements_count="ten", sampling_frequency_hz=10),
     "testing.sampling.measurements_count: must be a whole number"),
    (sampling(measurements_count=2.5, sampling_frequency_hz=10),
     "testing.sampling.measurements_count: must be a whole number"),
    (sampling(measurements_count=True, sampling_frequency_hz=10),
     "testing.sampling.measurements_count: must be a whole number"),
    # Values whose result is out of range, or too large for a float.
    (sampling(measurements_count=2, total_duration_seconds=1e-310), "out of range"),
    (sampling(total_duration_seconds=1e200, sampling_frequency_hz=1e200), "too large"),
    (sampling(measurements_count=10 ** 400, sampling_frequency_hz=10),
     "testing.sampling.measurements_count: must be a whole number"),
    # Unknown metric or plot type.
    (config(analysis={"statistical_metrics": ["mean", "mode"]}),
     "analysis.statistical_metrics: unknown 'mode'"),
    (config(analysis={"visualization": {"plot_types": ["pie"]}}),
     "analysis.visualization.plot_types: unknown 'pie'"),
    # Port out of range, missing or not a number.
    (config(ammeters={"greenlee": {**GREENLEE, "port": 0}}), "ammeters.greenlee.port"),
    (config(ammeters={"greenlee": {**GREENLEE, "port": 65536}}),
     "ammeters.greenlee.port: must be at most 65535"),
    (config(ammeters={"greenlee": {**GREENLEE, "port": "5000"}}), "ammeters.greenlee.port"),
    (config(ammeters={"greenlee": {"command": "X"}}), "ammeters.greenlee.port: is required"),
    # Ammeter names that are not safe in a file name.
    (config(ammeters={"greenlee:2": dict(GREENLEE)}), "ammeters.greenlee:2: the name may"),
    (config(ammeters={"../x": dict(GREENLEE)}), "ammeters.../x: the name may"),
    (config(ammeters={"my meter": dict(GREENLEE)}), "ammeters.my meter: the name may"),
    # Unknown logging level.
    (config(logging={"level": "VERBOSE"}), "logging.level: must be one of"),
    (config(logging={"level": "info"}), "logging.level: must be one of"),
    # Confidence level not strictly between 0 and 1.
    (config(analysis={"reliability": {"confidence_level": 0}}),
     "analysis.reliability.confidence_level"),
    (config(analysis={"reliability": {"confidence_level": 1}}),
     "analysis.reliability.confidence_level"),
    (config(analysis={"reliability": {"confidence_level": 1.5}}),
     "analysis.reliability.confidence_level"),
    # Settings that must be positive.
    (config(analysis={"reliability": {"bootstrap_resamples": 0}}),
     "analysis.reliability.bootstrap_resamples"),
    (config(testing={**BASE["testing"], "request_timeout_seconds": 0}),
     "testing.request_timeout_seconds: must be a positive number"),
    (config(testing={**BASE["testing"], "request_timeout_seconds": -1}),
     "testing.request_timeout_seconds: must be a positive number"),
    (config(testing={**BASE["testing"], "max_consecutive_failures": 0}),
     "testing.max_consecutive_failures"),
    (config(emulators={"ready_timeout_seconds": 0}), "emulators.ready_timeout_seconds"),
    # A host other than localhost when the framework starts the emulators.
    (config(ammeters={"greenlee": {**GREENLEE, "host": "192.0.2.10"}}),
     "ammeters.greenlee.host: must be localhost"),
    # Further checks: sections of the wrong kind, no ammeters, empty command, shared port.
    (config(testing="fast"), "testing: must be a mapping"),
    (config(ammeters={}), "ammeters: must define at least one ammeter"),
    (config(ammeters={"greenlee": {**GREENLEE, "command": " "}}),
     "ammeters.greenlee.command: must be non-empty text"),
    (config(ammeters={"greenlee": {**GREENLEE, "command": "\udce9"}}),
     "ammeters.greenlee.command: contains a character that UTF-8 cannot write"),
    (config(ammeters={"greenlee": dict(GREENLEE), "entes": {**GREENLEE, "type": "entes"}}),
     "ammeters.entes.port: 5000 on localhost is already used by ammeters.greenlee"),
    (config(emulators={"start": "yes"}), "emulators.start: must be true or false"),
])
def test_invalid_configuration_is_rejected(tmp_path, data, expected):
    assert expected in problems(tmp_path, data)


# Loads a file that does not exist; expects ConfigError naming the file.
def test_missing_file_is_rejected(tmp_path):
    missing = tmp_path / "nowhere.yaml"
    with pytest.raises(ConfigError, match="not found") as caught:
        load_settings(missing)
    assert str(missing) in str(caught.value)


# Loads a file that is not valid YAML; expects ConfigError saying so.
def test_invalid_yaml_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_settings(write_config(tmp_path, text="testing: [unclosed\n"))


# Loads a file that is valid YAML but not a mapping; expects ConfigError.
def test_file_that_is_not_a_mapping_is_rejected(tmp_path):
    with pytest.raises(ConfigError, match="must contain a mapping"):
        load_settings(write_config(tmp_path, text="- just\n- a list\n"))


# Gives a sampling block and an ammeters section that are not mappings; expects one message each.
def test_a_section_of_the_wrong_kind_gives_one_message(tmp_path):
    message = problems(tmp_path, config(testing={"sampling": [50, 10]}, ammeters=["greenlee"]))
    assert message.count("testing.sampling") == 1
    assert message.count("ammeters") == 1


# Loads a file with four problems in different sections; expects all four in one error.
def test_every_problem_is_reported_at_once(tmp_path):
    data = config(logging={"level": "LOUD"},
                  analysis={"statistical_metrics": ["mode"]},
                  ammeters={"greenlee": {**GREENLEE, "port": 99999}})
    data["testing"]["sampling"]["sampling_frequency_hz"] = -1
    message = problems(tmp_path, data)
    for path in ("logging.level", "analysis.statistical_metrics", "ammeters.greenlee.port",
                 "testing.sampling.sampling_frequency_hz"):
        assert path in message


# --------------------------------------------------------------- T-CFG-3 ---

# Overrides the count for one ammeter; expects that ammeter alone to use it, at the global frequency.
def test_per_ammeter_sampling_override_applies_to_that_ammeter_only(tmp_path):
    data = config(ammeters={
        "greenlee": dict(GREENLEE),
        "entes": {"port": 5001, "command": "MEASURE_ENTES -get_data",
                  "sampling": {"measurements_count": 20}},
    })
    settings = load(tmp_path, data)
    assert settings.ammeters["greenlee"].sampling == SamplingSettings(50, 5.0, 10.0)
    assert settings.ammeters["entes"].sampling == SamplingSettings(20, 2.0, 10.0)
    assert settings.sampling == SamplingSettings(50, 5.0, 10.0)


# Overrides with a null count and a duration; expects the null to drop the global count.
def test_override_set_to_null_removes_the_global_value(tmp_path):
    data = config(ammeters={"greenlee": {
        **GREENLEE, "sampling": {"measurements_count": None, "total_duration_seconds": 3}}})
    assert load(tmp_path, data).ammeters["greenlee"].sampling == SamplingSettings(30, 3.0, 10.0)


# Overrides with an invalid value, and with a value that conflicts with the global ones; expects errors naming the ammeter.
@pytest.mark.parametrize("override, expected", [
    ({"sampling_frequency_hz": -2},
     "ammeters.greenlee.sampling.sampling_frequency_hz: must be a positive number"),
    ({"total_duration_seconds": 9}, "ammeters.greenlee.sampling: measurements_count (50)"),
])
def test_invalid_override_is_rejected(tmp_path, override, expected):
    data = config(ammeters={"greenlee": {**GREENLEE, "sampling": override}})
    assert expected in problems(tmp_path, data)


# Loads the default configuration from another directory; expects it found and results_dir under the repository.
def test_default_path_and_results_dir_are_resolved_from_the_repository_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = load_settings()
    assert settings.config_path == REPO_ROOT / "config" / "config.yaml"
    assert settings.results_dir == REPO_ROOT / "results"
    assert load_settings("config/config.yaml").config_path == settings.config_path


# Sets a relative and an absolute results_dir; expects the relative one under the repository and the absolute one kept.
def test_results_dir_relative_and_absolute(tmp_path):
    relative = load(tmp_path, config(result_management={"results_dir": "elsewhere/out"}))
    assert relative.results_dir == REPO_ROOT / "elsewhere" / "out"
    absolute = load(tmp_path, config(result_management={"results_dir": str(tmp_path / "out")}))
    assert absolute.results_dir == tmp_path / "out"


# ---------------------------------------------------------------- T-CFG-4 ---

# Gives an unknown type; expects an error when the framework starts the emulators, and none otherwise.
def test_unknown_type_needs_emulators_start_false(tmp_path):
    meter = {**GREENLEE, "type": "fluke", "method": "Hall effect"}
    assert "ammeters.greenlee.type: no emulator for type 'fluke'" in problems(
        tmp_path, config(ammeters={"greenlee": meter}))
    settings = load(tmp_path, config(ammeters={"greenlee": meter}, emulators={"start": False}))
    assert settings.ammeters["greenlee"].type == "fluke"
    assert settings.emulators.start is False


# Leaves out type and method; expects the type to default to the name and the method to come from the type.
def test_type_defaults_to_name_and_method_to_the_type(tmp_path):
    data = config(ammeters={
        "entes": {"port": 5001, "command": "MEASURE_ENTES -get_data"},
        "greenlee_2": {"port": 5003, "command": "MEASURE_GREENLEE -get_measurement",
                       "type": "greenlee"},
    })
    ammeters = load(tmp_path, data).ammeters
    assert (ammeters["entes"].type, ammeters["entes"].method) == ("entes", "Hall effect")
    assert (ammeters["greenlee_2"].type, ammeters["greenlee_2"].method) == ("greenlee", "Ohm's law")


# Adds greenlee_2 without a type; expects the error to say the type defaults to the name and how to fix it.
def test_type_left_to_default_to_the_name_is_explained(tmp_path):
    data = config(ammeters={"greenlee_2": {**GREENLEE, "method": "Ohm's law"}})
    message = problems(tmp_path, data)
    assert "defaults to the ammeter's name" in message
    assert "set type to one of greenlee, entes, circutor" in message


# Gives an unknown type without a method; expects an error asking for the method.
def test_unknown_type_requires_a_method(tmp_path):
    data = config(ammeters={"bench": {**GREENLEE, "type": "fluke"}}, emulators={"start": False})
    assert "ammeters.bench.method: required" in problems(tmp_path, data)


# Uses another host with emulators.start false; expects it accepted (real ammeters can be elsewhere).
def test_other_host_is_accepted_for_running_ammeters(tmp_path):
    data = config(ammeters={"greenlee": {**GREENLEE, "host": "192.0.2.10"}},
                  emulators={"start": False})
    assert load(tmp_path, data).ammeters["greenlee"].host == "192.0.2.10"


# ------------------------------------------------------ committed config ---

# Loads the committed config.yaml; expects it valid. Its values are not pinned,
# because they are meant to be changed by editing the file (BON-8).
def test_committed_configuration_loads():
    assert load_settings().ammeters


# Ends a command with a line break, as some instruments need; expects it sent exactly as written.
def test_command_is_kept_as_written(tmp_path):
    settings = load(tmp_path, config(ammeters={"greenlee": {**GREENLEE, "command": "MEASURE?\r\n"}}))
    assert settings.ammeters["greenlee"].command_bytes == b"MEASURE?\r\n"


# Leaves out every optional setting; expects the defaults of design section 5.
def test_defaults(tmp_path):
    settings = load(tmp_path, BASE)
    assert settings.request_timeout_s == 1.0
    assert settings.max_consecutive_failures == 3
    assert (settings.emulators.start, settings.emulators.ready_timeout_s) == (True, 10.0)
    assert settings.analysis.statistical_metrics == ("mean", "median", "std_dev", "min", "max")
    reliability = settings.analysis.reliability
    assert (reliability.bootstrap_resamples, reliability.confidence_level) == (2000, 0.95)
    assert settings.analysis.visualization.enabled is True
    assert len(settings.analysis.visualization.plot_types) == 5
    assert settings.results_dir == REPO_ROOT / "results"
    assert settings.log_level == "INFO"
    spec = settings.ammeters["greenlee"]
    assert (spec.type, spec.method, spec.host) == ("greenlee", "Ohm's law", "localhost")


# Compares each committed ammeter's command with the one its emulator answers; expects them equal. Types with no emulator are skipped.
def test_committed_commands_match_the_emulators():
    for spec in load_settings().ammeters.values():
        if spec.type not in EMULATOR_CLASSES:
            continue  # a real ammeter, used with emulators.start: false
        emulator = EMULATOR_CLASSES[spec.type](port=0)
        assert spec.command_bytes == emulator.get_current_command, spec.name


# Tries to change a loaded setting; expects the settings to be read-only.
def test_settings_are_read_only():
    settings = load_settings()
    with pytest.raises(AttributeError):
        settings.sampling.count = 3
    with pytest.raises(TypeError):
        settings.ammeters["new"] = None


# Pickles and deep-copies the settings; expects equal copies, because a child
# process on Windows and macOS receives its data by pickling (design, D1).
def test_settings_can_be_pickled_and_copied():
    settings = load_settings()
    assert pickle.loads(pickle.dumps(settings)) == settings
    assert copy.deepcopy(settings) == settings


# Passes command-line values with an invalid global block and an ammeter override in the file; expects the
# values to replace both.
def test_command_line_sampling_replaces_every_block_in_the_file(tmp_path):
    data = sampling(measurements_count=-1)
    data["ammeters"]["greenlee"]["sampling"] = {"measurements_count": 20}
    path = write_config(tmp_path, text=yaml.safe_dump(data))
    settings = load_settings(path, sampling_override(duration_s=2, frequency_hz=5))
    assert settings.sampling == settings.ammeters["greenlee"].sampling == SamplingSettings(10, 2.0, 5.0)


# Passes an empty override, as when no option is given; expects the file's values.
def test_empty_override_keeps_the_file(tmp_path):
    path = write_config(tmp_path, text=yaml.safe_dump(BASE))
    assert load_settings(path, sampling_override()) == load_settings(path)
