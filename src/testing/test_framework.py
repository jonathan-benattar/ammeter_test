"""The testing framework: one call tests any configured ammeter (API-1), and another compares
runs (BON-3; design, section 3.5)."""
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Union

from Ammeters.launcher import EmulatorProcess
from src.errors import AmmeterTestError, ConfigError
from src.reporting.text import comparison_markdown, run_markdown
from src.results.models import Comparison, TestRun
from src.results.store import ResultStore
from src.testing.ammeter import TcpAmmeter
from src.testing.sampler import COMPLETED, take_samples
from src.utils.logger import TestLogger

from ..utils.config import AmmeterSpec, load_config, load_settings, resolve_from_repo_root

_log = logging.getLogger(__name__)

# Under the current directory, next to the files of the supplied TestLogger.
EMULATOR_LOG = Path("results/logs/emulators.log")


class AmmeterTestFramework:
    """Tests the ammeters in a configuration file, and saves the results.

    Use it in a ``with`` block, or call ``close()``, to stop the emulators it
    starts::

        if __name__ == "__main__":
            with AmmeterTestFramework() as framework:
                run = framework.run_test("greenlee")

    The ``__name__`` check is needed in a script: the emulators run in a new
    Python process, which imports the script again.
    """

    def __init__(self, config_path: str = "config/config.yaml",
                 sampling: Optional[Mapping] = None):
        """Load and check the configuration; raises ``ConfigError`` if it is invalid.

        ``sampling`` replaces the file's sampling settings; build it with
        ``sampling_override()``.
        """
        # A relative path is taken from the repository root (design, section 3.1).
        config_path = str(resolve_from_repo_root(config_path))
        # First, because it reports a missing or invalid file as a ConfigError.
        self.settings = load_settings(config_path, sampling)
        self.config = load_config(config_path)
        self._warnings_shown = False
        self.store = ResultStore(self.settings.results_dir)
        self._emulators: Optional[EmulatorProcess] = None

    def run_test(self, ammeter_type: str) -> Dict:
        """Test one ammeter, save the run with its report, and return it.

        ``ammeter_type`` is the ammeter's name under ``ammeters:`` in the
        configuration. The dictionary has the same structure for every
        ammeter (API-2), and equals ``self.store.load(run_id)``. Failed readings
        do not raise an error: they are recorded, and ``status`` shows them.

        Raises ``ConfigError`` for an unknown name or a port in use,
        ``AmmeterUnreachableError`` if the emulators do not start, and
        ``ResultStoreError`` if the run cannot be saved.
        """
        spec = self.ammeter(ammeter_type)
        log = self._logger(spec.name)
        try:
            return self._run(spec, log)
        except BaseException as err:   # including Ctrl+C
            # With its traceback, so it goes to the log file only. The caller
            # reports the error to the user.
            log.logger.error("The run was stopped by %s", type(err).__name__, exc_info=True)
            raise
        finally:
            log.close()

    def run_all(self) -> List[Dict]:
        """Test every configured ammeter, one after another (D3), and return the runs."""
        return [self.run_test(name) for name in self.settings.ammeters]

    def compare(self, runs: Sequence[Union[str, Dict]]) -> Dict:
        """Rank runs by precision, save the comparison with its report, and return it.

        ``runs`` holds run IDs, dictionaries returned by ``run_test()`` or
        ``store.load()``, or both. Runs of different ammeters give the ranking
        of the ammeters (BON-3 to BON-5); runs of one ammeter show how it has
        changed (RES-3). The dictionary is the content of ``comparison.json``,
        plus the side-by-side table as a ``DataFrame`` under ``table``.

        Raises ``ConfigError`` for fewer than two runs or a run given twice,
        and ``ResultStoreError`` if a run cannot be loaded or the comparison
        cannot be saved.
        """
        ids = [run if isinstance(run, str) else run["run_id"] for run in runs]
        if len(ids) < 2:
            raise ConfigError(f"a comparison needs at least two runs, got {len(ids)}")
        repeated = sorted({run_id for run_id in ids if ids.count(run_id) > 1})
        if repeated:
            raise ConfigError(f"cannot compare a run with itself: {', '.join(repeated)}")
        loaded = [self.store.load(run) if isinstance(run, str) else run for run in runs]

        analysis = self.settings.analysis
        comparison = self.store.save_comparison(
            Comparison.from_runs(loaded, analysis.reliability),
            report=lambda saved: comparison_markdown(saved, analysis.statistical_metrics))
        return comparison.to_dict()

    def ammeter(self, name: str) -> AmmeterSpec:
        """The settings of one ammeter. Raises ``ConfigError`` if the name is unknown."""
        try:
            return self.settings.ammeters[name]
        except KeyError:
            raise ConfigError(
                f"unknown ammeter {name!r}; {self.settings.config_path} defines "
                f"{', '.join(self.settings.ammeters)}") from None

    def close(self) -> None:
        """Stop the emulators, if this framework started them."""
        if self._emulators is not None:
            self._emulators.stop()
            self._emulators = None

    def __enter__(self) -> "AmmeterTestFramework":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    def _run(self, spec: AmmeterSpec, log: TestLogger) -> Dict:
        settings = self.settings
        # Shown once, and only when samples are taken: the warnings are about the
        # sampling settings, which compare() does not use for stored runs.
        for warning in settings.warnings:
            log.info(f"Configuration: {warning}")
            if not self._warnings_shown:
                _log.warning("Configuration warning: %s", warning)
        self._warnings_shown = True
        self.store.check_usable()
        self._start_emulators()

        log.info(f"Testing {spec.name} on {spec.host}:{spec.port}: {spec.sampling.count} samples "
                 f"at {spec.sampling.frequency_hz:g} Hz")
        result = take_samples(TcpAmmeter.from_spec(spec, settings.request_timeout_s),
                              spec.sampling, settings.max_consecutive_failures)
        for sample in result.samples:
            if not sample.ok:
                log.info(f"Sample {sample.index} failed: {sample.error}")

        metrics = settings.analysis.statistical_metrics
        run = self.store.save(TestRun.from_sampling(spec, settings.request_timeout_s, result),
                              report=lambda saved: run_markdown(saved, metrics))
        log.info(f"Saved run {run.run_id}: {run.status}")
        if run.status != COMPLETED:
            log.warning(f"{spec.name}: {result.failed_count} of {len(result.samples)} readings "
                        f"failed; the run is {run.status}")
        return run.to_dict()

    def _start_emulators(self) -> None:
        """Start an emulator for every ammeter, once, if the configuration asks for it."""
        settings = self.settings
        if not settings.emulators.start or self._emulators is not None:
            return
        emulators = EmulatorProcess(
            [(spec.type, spec.port) for spec in settings.ammeters.values()], EMULATOR_LOG)
        try:
            emulators.start(settings.emulators.ready_timeout_s)
        except ConfigError as err:   # a port is in use
            raise ConfigError(
                f"cannot start the emulators: {err}. Stop the other program, change the port "
                f"under ammeters: in {settings.config_path}, or set emulators.start: false "
                f"to use the ammeters already running") from err
        except OSError as err:
            raise AmmeterTestError(f"cannot start the emulators: {err}") from err
        self._emulators = emulators

    def _logger(self, name: str) -> TestLogger:
        try:
            return TestLogger(name, self.settings.log_level)
        except OSError as err:
            raise AmmeterTestError(f"cannot write the log file: {err}") from err
