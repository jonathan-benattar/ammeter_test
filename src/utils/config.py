import yaml
from typing import Dict

def load_config(config_path: str) -> Dict:
    """
    טעינת קובץ הקונפיגורציה
    """
    with open(config_path, 'r') as f:
        return yaml.safe_load(f)


# ---------------------------------------------------------------------------
# Validated settings (design, section 3.1).
#
# load_config() above is the supplied loader and stays unchanged: it only
# reads the YAML. load_settings() calls it, checks every value, and returns
# frozen data classes. The rest of the framework reads only these classes,
# never the raw dictionary.
# ---------------------------------------------------------------------------

import math
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator, List, Mapping, Optional, Tuple

from Ammeters.launcher import EMULATOR_CLASSES, EMULATOR_HOST
from src.errors import ConfigError

# The repository root. Relative paths (the configuration file and
# results_dir) are resolved from here, so the framework works wherever it is
# started from.
REPO_ROOT = Path(__file__).resolve().parents[2]

DEFAULT_CONFIG_PATH = "config/config.yaml"

# Measurement method of each kind of ammeter the framework can start. An
# ammeter of another type must give its method, because reports name it.
DEFAULT_METHODS = {
    "greenlee": "Ohm's law",
    "entes": "Hall effect",
    "circutor": "Rogowski coil integration",
}

STATISTICAL_METRICS = ("mean", "median", "std_dev", "min", "max")
PLOT_TYPES = ("time_series", "histogram", "comparison_boxplot", "robust_cv", "timing")
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")

# An ammeter name becomes part of a run ID and of a directory name, so it is
# limited to characters that are safe in file names on every system, and
# cannot contain "/" or "..".
_NAME_PATTERN = re.compile(r"[A-Za-z0-9_-]+")

# The three sampling keys; any two of them are enough (Q3, Q6).
_COUNT = "measurements_count"
_DURATION = "total_duration_seconds"
_FREQUENCY = "sampling_frequency_hz"
_SAMPLING_KEYS = (_COUNT, _DURATION, _FREQUENCY)

# Where a problem with a value from the command line is reported, and the
# option that sets each key, so that the message names what the user typed.
_COMMAND_LINE = "command line"
_SAMPLING_OPTIONS = {_COUNT: "--count", _DURATION: "--duration", _FREQUENCY: "--frequency"}

# Relative tolerance for floating-point comparisons of sampling values: whether
# three values agree, and whether duration x frequency is a whole number.
_REL_TOL = 1e-9

# A standard deviation needs at least two values.
_MIN_COUNT = 2

# Marks a setting that has no default and must be given.
_REQUIRED = object()


class ReadOnlyMapping(Mapping):
    """A mapping that cannot be changed after it is built.

    Used instead of ``types.MappingProxyType`` because, unlike it, this can be
    pickled and copied: on Windows and macOS, ``multiprocessing`` passes data
    to a child process (design, D1) by pickling it.
    """

    def __init__(self, data: Mapping):
        self._data = dict(data)

    def __getitem__(self, key):
        return self._data[key]

    def __iter__(self) -> Iterator:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self._data!r})"


@dataclass(frozen=True)
class SamplingSettings:
    """Resolved sampling settings: all three values, consistent with each other.

    Samples are due at 0, T, 2T, ... where T = 1 / frequency, and each sample
    owns one interval, so duration = count / frequency.
    """
    count: int
    duration_s: float
    frequency_hz: float

    @property
    def interval_s(self) -> float:
        """Time between two samples, in seconds."""
        return 1.0 / self.frequency_hz


@dataclass(frozen=True)
class AmmeterSpec:
    """One ammeter from the ``ammeters:`` section, with defaults applied."""
    name: str          # key under ammeters:, used in run IDs and reports
    type: str          # kind of ammeter; which emulator to start
    method: str        # measurement method, for reports
    host: str
    port: int
    command: str
    sampling: SamplingSettings   # the global block, or this ammeter's override

    @property
    def command_bytes(self) -> bytes:
        """The command as sent over TCP."""
        return self.command.encode("utf-8")


@dataclass(frozen=True)
class EmulatorSettings:
    """Whether the framework starts the emulators, and how long it waits for them."""
    start: bool
    ready_timeout_s: float


@dataclass(frozen=True)
class ReliabilitySettings:
    """Settings of the bootstrap used to compare ammeters (BON-4, BON-5)."""
    bootstrap_resamples: int
    confidence_level: float
    seed: Optional[int]    # None: a different random draw each time


@dataclass(frozen=True)
class VisualizationSettings:
    """Which plots are drawn (BON-1)."""
    enabled: bool
    plot_types: Tuple[str, ...]


@dataclass(frozen=True)
class AnalysisSettings:
    """The ``analysis:`` section."""
    statistical_metrics: Tuple[str, ...]
    reliability: ReliabilitySettings
    visualization: VisualizationSettings


@dataclass(frozen=True)
class Settings:
    """The whole validated configuration."""
    config_path: Path
    sampling: SamplingSettings            # the global block
    request_timeout_s: float
    max_consecutive_failures: int
    emulators: EmulatorSettings
    ammeters: Mapping[str, AmmeterSpec]   # read-only, in the file's order
    analysis: AnalysisSettings
    results_dir: Path                     # absolute
    log_level: str
    warnings: Tuple[str, ...] = ()        # for example a rounded count


def resolve_from_repo_root(path) -> Path:
    """Return ``path`` as an absolute path; a relative one is taken from the repository root."""
    path = Path(path).expanduser()
    return path if path.is_absolute() else REPO_ROOT / path


def sampling_override(count: Optional[int] = None, duration_s: Optional[float] = None,
                      frequency_hz: Optional[float] = None) -> dict:
    """The sampling values given on the command line, for ``load_settings()``.

    Values left as None are left out; with none given, the result is empty.
    """
    values = {_COUNT: count, _DURATION: duration_s, _FREQUENCY: frequency_hz}
    return {key: value for key, value in values.items() if value is not None}


def load_settings(config_path=DEFAULT_CONFIG_PATH,
                  override: Optional[Mapping] = None) -> Settings:
    """Read, validate and resolve the configuration file.

    A relative ``config_path`` is resolved from the repository root. Every
    problem is collected before raising, so the user sees all of them at
    once; each one names the YAML path of the setting, or its command-line option.

    ``override``, if not empty, holds sampling values from the command line
    (see ``sampling_override()``). They replace every sampling block in the
    file, including those of single ammeters, and are checked in the same way.

    Raises ``ConfigError`` if the file is missing, cannot be read, is not
    valid YAML, or holds any invalid value. Warnings, such as a sample count
    rounded down (Q9), are kept in ``Settings.warnings``. The framework shows
    them; commands that take no samples have no use for them.
    """
    path = resolve_from_repo_root(config_path)
    try:
        raw = load_config(str(path))
    except FileNotFoundError as err:
        raise ConfigError(f"configuration file not found: {path}") from err
    except UnicodeDecodeError as err:
        raise ConfigError(
            f"{path}: cannot be read in the system's default encoding; "
            f"use ASCII characters only (Q12)") from err
    except yaml.YAMLError as err:
        raise ConfigError(f"{path}: not valid YAML ({err})") from err
    except OSError as err:
        raise ConfigError(f"cannot read configuration file {path}: {err}") from err

    return _Validator(path, override).build(raw)


def _fmt(value: float) -> str:
    """Format a number for a message: at most 3 decimals, no trailing zeros."""
    return f"{round(value, 3):g}"


def _is_number(value: Any) -> bool:
    # bool is a subclass of int in Python, but "true" is not a number.
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite_float(value: Any) -> Optional[float]:
    """``value`` as a finite float; None if it is not a number, or is nan, infinite,
    or an integer too large for a float."""
    if not _is_number(value):
        return None
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


class _Validator:
    """Checks the raw dictionary and builds ``Settings``, collecting every problem."""

    def __init__(self, path: Path, override: Optional[Mapping] = None):
        self.path = path
        self.override = override or {}   # sampling values from the command line
        self.problems: List[str] = []
        self.warnings: List[str] = []

    def problem(self, message: str) -> None:
        self.problems.append(message)

    # --- generic checks -----------------------------------------------------
    # Each returns the checked value, or None after recording a problem.

    def section(self, data: Mapping, key: str, where: str) -> Mapping:
        """The mapping under ``key``; empty if missing or null."""
        value = data.get(key)
        if value is None:
            return {}
        if not isinstance(value, Mapping):
            self.problem(f"{where}: must be a mapping of settings, got {value!r}")
            return {}
        return value

    def value(self, data: Mapping, key: str, where: str, default: Any) -> Any:
        """The value under ``key``; ``default`` if missing or null."""
        value = data.get(key)
        if value is None:
            if default is _REQUIRED:
                self.problem(f"{where}: is required")
            return None if default is _REQUIRED else default
        return value

    def positive_number(self, value: Any, where: str) -> Optional[float]:
        if value is None:
            return None
        number = _finite_float(value)
        if number is None or number <= 0:
            self.problem(f"{where}: must be a positive number, got {value!r}")
            return None
        return number

    def whole_number(self, value: Any, where: str, minimum: int, why: str = "") -> Optional[int]:
        if value is None:
            return None
        number = _finite_float(value)
        if number is None or not number.is_integer() or value < minimum:
            self.problem(f"{where}: must be a whole number of at least {minimum}{why}, "
                         f"got {value!r}")
            return None
        return int(value)

    def boolean(self, value: Any, where: str) -> Optional[bool]:
        if not isinstance(value, bool):
            self.problem(f"{where}: must be true or false, got {value!r}")
            return None
        return value

    def text(self, value: Any, where: str, strip: bool = True) -> Optional[str]:
        """Non-empty text; ``strip`` removes spaces and line breaks around it."""
        if value is None:
            return None
        if not isinstance(value, str) or not value.strip():
            self.problem(f"{where}: must be non-empty text, got {value!r}")
            return None
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:   # half of a surrogate pair, such as "\udce9"
            self.problem(f"{where}: contains a character that UTF-8 cannot write, got {value!r}")
            return None
        return value.strip() if strip else value

    def names(self, value: Any, where: str, allowed: Tuple[str, ...]) -> Tuple[str, ...]:
        """A list of names, each one of ``allowed``."""
        if not isinstance(value, list):
            self.problem(f"{where}: must be a list, got {value!r}")
            return ()
        unknown = [item for item in value if item not in allowed]
        if unknown:
            self.problem(f"{where}: unknown {', '.join(repr(u) for u in unknown)}; "
                         f"choose from {', '.join(allowed)}")
            return ()
        return tuple(value)

    # --- sampling (SAMP-1 to SAMP-3) ----------------------------------------

    @staticmethod
    def _sampling_name(key: str, where: str) -> str:
        """What the user calls a sampling key: its option on the command line, or the key."""
        return _SAMPLING_OPTIONS[key] if where == _COMMAND_LINE else key

    def sampling_values(self, raw: Mapping, where: str) -> Optional[dict]:
        """Check each sampling value that is set; return them, or None if any is invalid."""
        values = {}
        ok = True
        for key in _SAMPLING_KEYS:
            value = raw.get(key)
            if value is None:
                continue
            setting = (_SAMPLING_OPTIONS[key] if where == _COMMAND_LINE
                       else f"{where}.{key}")
            if key == _COUNT:
                checked = self.whole_number(
                    value, setting, _MIN_COUNT,
                    " (a standard deviation needs two samples)")
            else:
                checked = self.positive_number(value, setting)
            if checked is None:
                ok = False
            else:
                values[key] = checked
        return values if ok else None

    def resolve_sampling(self, values: dict, where: str) -> Optional[SamplingSettings]:
        """Work out the missing sampling value from the two given (design, section 3.1)."""
        given = [self._sampling_name(key, where) for key in _SAMPLING_KEYS if key in values]
        if len(given) < 2:
            names = [self._sampling_name(key, where) for key in _SAMPLING_KEYS]
            self.problem(f"{where}: set at least two of {', '.join(names)}; "
                         f"got {', '.join(given) or 'none'}")
            return None
        resolved = self._resolve_given(values, where)
        if resolved is None:
            return None
        if not all(math.isfinite(v) and v > 0 for v in
                   (resolved.count, resolved.duration_s, resolved.frequency_hz)):
            self.problem(f"{where}: these values give {resolved.count} samples over "
                         f"{resolved.duration_s} s at {resolved.frequency_hz} Hz, which is "
                         f"out of range")
            return None
        return resolved

    def _resolve_given(self, values: dict, where: str) -> Optional[SamplingSettings]:
        """Resolve two or three checked sampling values; None after recording a problem."""
        given = [key for key in _SAMPLING_KEYS if key in values]
        count = values.get(_COUNT)
        duration = values.get(_DURATION)
        frequency = values.get(_FREQUENCY)
        count_name, duration_name, frequency_name = (
            self._sampling_name(key, where) for key in _SAMPLING_KEYS)

        if len(given) == 3:
            if not math.isclose(count, duration * frequency, rel_tol=_REL_TOL):
                self.problem(
                    f"{where}: {count_name} ({count}), {duration_name} ({_fmt(duration)}) and "
                    f"{frequency_name} ({_fmt(frequency)}) disagree: {_fmt(duration)} s at "
                    f"{_fmt(frequency)} Hz gives {_fmt(duration * frequency)} samples; "
                    f"set only two of them")
                return None
            return SamplingSettings(count, duration, frequency)
        if duration is None:
            return SamplingSettings(count, count / frequency, frequency)
        if frequency is None:
            return SamplingSettings(count, duration, count / duration)

        # Duration and frequency: the count must be a whole number (Q9). A
        # product within the tolerance of a whole number is taken as that
        # number, so 0.3 s x 10 Hz (2.9999999999999996) gives 3, not 2.
        product = duration * frequency
        if not math.isfinite(product):
            self.problem(f"{where}: {duration_name} x {frequency_name} is too large")
            return None
        nearest = round(product)
        exact = math.isclose(product, nearest, rel_tol=_REL_TOL)
        count = nearest if exact else math.floor(product)
        if count < _MIN_COUNT:
            self.problem(f"{where}: {_fmt(duration)} s at {_fmt(frequency)} Hz gives "
                         f"{count} sample(s); at least {_MIN_COUNT} are needed")
            return None
        if exact:
            return SamplingSettings(count, duration, frequency)
        actual = count / frequency
        self.warnings.append(
            f"{where}: {_fmt(duration)} s at {_fmt(frequency)} Hz gives {_fmt(product)} "
            f"samples; taking {count} samples, {_fmt(actual)} s")
        return SamplingSettings(count, actual, frequency)

    # --- whole file ---------------------------------------------------------

    def build(self, raw: Any) -> Settings:
        if raw is None:
            raw = {}  # empty file
        if not isinstance(raw, Mapping):
            raise ConfigError(f"{self.path}: must contain a mapping of settings, got {raw!r}")

        testing = self.section(raw, "testing", "testing")
        before = len(self.problems)
        if self.override:
            sampling_where, raw_sampling = _COMMAND_LINE, self.override
        else:
            sampling_where = "testing.sampling"
            raw_sampling = self.section(testing, "sampling", sampling_where)
        sampling_ok = len(self.problems) == before
        global_values = self.sampling_values(raw_sampling, sampling_where)
        sampling = (self.resolve_sampling(global_values, sampling_where)
                    if global_values is not None and sampling_ok else None)
        request_timeout = self.positive_number(
            self.value(testing, "request_timeout_seconds", "", 1.0),
            "testing.request_timeout_seconds")
        max_failures = self.whole_number(
            self.value(testing, "max_consecutive_failures", "", 3),
            "testing.max_consecutive_failures", 1)

        emulators_raw = self.section(raw, "emulators", "emulators")
        start = self.boolean(self.value(emulators_raw, "start", "", True), "emulators.start")
        ready_timeout = self.positive_number(
            self.value(emulators_raw, "ready_timeout_seconds", "", 10.0),
            "emulators.ready_timeout_seconds")

        ammeters = self.ammeters(raw, raw_sampling, global_values, sampling, start)
        analysis = self.analysis(raw)

        results_raw = self.section(raw, "result_management", "result_management")
        results_dir = self.text(self.value(results_raw, "results_dir", "", "results"),
                                "result_management.results_dir")

        logging_raw = self.section(raw, "logging", "logging")
        level = self.value(logging_raw, "level", "", "INFO")
        if level not in LOG_LEVELS:
            self.problem(f"logging.level: must be one of {', '.join(LOG_LEVELS)}, got {level!r}")
            level = None

        if self.problems:
            listed = "\n".join(f"  - {p}" for p in self.problems)
            raise ConfigError(f"invalid configuration in {self.path}:\n{listed}")
        return Settings(
            config_path=self.path,
            sampling=sampling,
            request_timeout_s=request_timeout,
            max_consecutive_failures=max_failures,
            emulators=EmulatorSettings(start, ready_timeout),
            ammeters=ReadOnlyMapping(ammeters),
            analysis=analysis,
            results_dir=resolve_from_repo_root(results_dir),
            log_level=level,
            warnings=tuple(self.warnings),
        )

    def ammeters(self, raw: Mapping, raw_sampling: Mapping, global_values: Optional[dict],
                 global_sampling: Optional[SamplingSettings],
                 start: Optional[bool]) -> dict:
        """Check the ``ammeters:`` section and return {name: AmmeterSpec}."""
        before = len(self.problems)
        section = self.section(raw, "ammeters", "ammeters")
        if not section:
            if len(self.problems) == before:
                self.problem("ammeters: must define at least one ammeter")
            return {}
        specs = {}
        used = {}   # (host, port) -> name of the ammeter that has it
        for name, entry in section.items():
            where = f"ammeters.{name}"
            if not isinstance(name, str) or not _NAME_PATTERN.fullmatch(name):
                self.problem(f"{where}: the name may contain only letters, digits, "
                             f"'_' and '-', got {name!r}")
            if not isinstance(entry, Mapping):
                self.problem(f"{where}: must be a mapping of settings, got {entry!r}")
                continue

            port = self.value(entry, "port", f"{where}.port", _REQUIRED)
            if port is not None:
                port = self.whole_number(port, f"{where}.port", 1)
                if port is not None and port > 65535:
                    self.problem(f"{where}.port: must be at most 65535, got {port}")
                    port = None
            # Not stripped: some instruments need a line break to end a command.
            command = self.text(self.value(entry, "command", f"{where}.command", _REQUIRED),
                                f"{where}.command", strip=False)
            kind = self.text(self.value(entry, "type", "", str(name)), f"{where}.type")
            host = self.text(self.value(entry, "host", "", EMULATOR_HOST), f"{where}.host")

            # An emulator is needed only when the framework starts them; with
            # real ammeters, the type is free text (design, section 5).
            if start and kind is not None and kind not in EMULATOR_CLASSES:
                self.problem(
                    f"{where}.type: no emulator for type {kind!r} (the type defaults to "
                    f"the ammeter's name); set type to one of "
                    f"{', '.join(EMULATOR_CLASSES)}, or set emulators.start: false to use "
                    f"an ammeter that is already running")
            if start and host is not None and host != EMULATOR_HOST:
                self.problem(f"{where}.host: must be {EMULATOR_HOST} when the framework "
                             f"starts the emulators (emulators.start: true), got {host!r}")

            method = self.value(entry, "method", "", DEFAULT_METHODS.get(kind))
            if method is None and kind is not None:
                self.problem(f"{where}.method: required, because type {kind!r} has no "
                             f"default method")
            method = self.text(method, f"{where}.method")

            if host is not None and port is not None:
                other = used.setdefault((host, port), name)
                if other != name:
                    self.problem(f"{where}.port: {port} on {host} is already used by "
                                 f"ammeters.{other}")

            sampling = self.ammeter_sampling(entry, where, raw_sampling, global_values,
                                             global_sampling)
            if None not in (port, command, kind, host, method, sampling):
                specs[name] = AmmeterSpec(name, kind, method, host, port, command, sampling)
        return specs

    def ammeter_sampling(self, entry: Mapping, where: str, raw_sampling: Mapping,
                         global_values: Optional[dict],
                         global_sampling: Optional[SamplingSettings]
                         ) -> Optional[SamplingSettings]:
        """The ammeter's sampling: the global block, or the global block with its override.

        Keys in the override replace the same keys of the global block, and
        the others are kept; a key set to null in the override is removed.
        The result is resolved with the same rules as the global block.
        Values from the command line replace this override too.
        """
        if self.override or "sampling" not in entry:
            return global_sampling
        override = self.section(entry, "sampling", f"{where}.sampling")
        override_values = self.sampling_values(override, f"{where}.sampling")
        if global_values is None or override_values is None:
            return None  # the problem is already recorded
        merged = {**raw_sampling, **override}
        values = {key: (override_values if key in override else global_values)[key]
                  for key in _SAMPLING_KEYS if merged.get(key) is not None}
        return self.resolve_sampling(values, f"{where}.sampling")

    def analysis(self, raw: Mapping) -> Optional[AnalysisSettings]:
        """Check the ``analysis:`` section."""
        section = self.section(raw, "analysis", "analysis")
        metrics = self.names(
            self.value(section, "statistical_metrics", "", list(STATISTICAL_METRICS)),
            "analysis.statistical_metrics", STATISTICAL_METRICS)

        reliability = self.section(section, "reliability", "analysis.reliability")
        resamples = self.whole_number(
            self.value(reliability, "bootstrap_resamples", "", 2000),
            "analysis.reliability.bootstrap_resamples", 1)
        confidence = self.value(reliability, "confidence_level", "", 0.95)
        if not _is_number(confidence) or not 0 < confidence < 1:
            self.problem(f"analysis.reliability.confidence_level: must be a number between "
                         f"0 and 1 (not including either), got {confidence!r}")
            confidence = None
        seed = reliability.get("seed")
        if seed is not None:
            seed = self.whole_number(seed, "analysis.reliability.seed", 0)

        visualization = self.section(section, "visualization", "analysis.visualization")
        enabled = self.boolean(self.value(visualization, "enabled", "", True),
                               "analysis.visualization.enabled")
        plot_types = self.names(self.value(visualization, "plot_types", "", list(PLOT_TYPES)),
                                "analysis.visualization.plot_types", PLOT_TYPES)

        return AnalysisSettings(
            statistical_metrics=metrics,
            reliability=ReliabilitySettings(resamples, float(confidence or 0), seed),
            visualization=VisualizationSettings(bool(enabled), plot_types),
        )
