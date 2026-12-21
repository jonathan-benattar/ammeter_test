"""Command line of the framework: ``python -m src`` (design, section 3.12)."""
import argparse
import sys
from pathlib import Path
from typing import Dict, List, Optional

from src.errors import AmmeterTestError, ConfigError
from src.reporting.text import comparison_text, run_text
from src.results.store import ResultStore
from src.simulation.faults import FAULT_MODES
from src.testing.sampler import COMPLETED
from src.testing.test_framework import AmmeterTestFramework
from src.utils.config import DEFAULT_CONFIG_PATH, AmmeterSpec, load_settings, sampling_override
from src.utils.console import use_utf8_output

# Exit codes, the same as main.py's (Q13).
EXIT_OK = 0             # every run taken completed with no failed readings
EXIT_FAILED = 1         # a reading failed, or an error stopped the command
EXIT_INVALID_INPUT = 2  # invalid configuration or arguments, or a port in use; argparse also uses 2


def main(argv: Optional[List[str]] = None) -> int:
    """Run one command and return its exit code."""
    use_utf8_output()
    args = _parser().parse_args(argv)
    try:
        return args.command(args)
    except ConfigError as err:
        print(f"Error: {err}", file=sys.stderr)
        return EXIT_INVALID_INPUT
    except AmmeterTestError as err:
        print(f"Error: {err}", file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        print("Stopped. A run that had not finished is not saved.", file=sys.stderr)
        return EXIT_FAILED


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src", description="Test ammeters.")
    commands = parser.add_subparsers(title="commands", required=True, metavar="COMMAND")

    # Every command needs the configuration: it says where the results are.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--config", metavar="PATH", default=DEFAULT_CONFIG_PATH,
                        help="configuration file; a relative path is taken from the repository "
                             "root (default: %(default)s)")

    run = commands.add_parser(
        "run", parents=[common], help="test ammeters and save the results",
        description="Test ammeters and save the results. Any of --count, --duration and "
                    "--frequency replaces all the sampling settings in the file, so give two.")
    run.add_argument("--ammeter", metavar="NAME", nargs="+", action="extend",
                     help="ammeters to test (default: every configured ammeter)")
    run.add_argument("--count", metavar="N", type=int, help="number of samples")
    run.add_argument("--duration", metavar="S", type=float, help="length of the run in seconds")
    run.add_argument("--frequency", metavar="HZ", type=float, help="samples per second")
    run.add_argument("--simulate-fault", metavar="MODE", choices=FAULT_MODES,
                     help="make every emulator answer with a fault, to show how errors are "
                          f"handled: {', '.join(FAULT_MODES)}")
    run.set_defaults(command=_run)

    compare = commands.add_parser(
        "compare", parents=[common], help="rank runs by precision and save the comparison",
        description="Rank runs by precision and save the comparison. Without run IDs, test every "
                    "configured ammeter first and compare those runs.")
    compare.add_argument("run_ids", metavar="RUN_ID", nargs="*",
                         help="saved runs to compare, as shown by list (at least two)")
    compare.set_defaults(command=_compare)

    list_ = commands.add_parser("list", parents=[common], help="list the saved runs")
    list_.add_argument("--ammeter", metavar="NAME", help="only runs of this ammeter")
    list_.add_argument("--type", metavar="TYPE", help="only runs of this type of ammeter")
    list_.set_defaults(command=_list)

    show = commands.add_parser("show", parents=[common], help="show the report of a saved run")
    show.add_argument("run_id", metavar="RUN_ID", help="a run ID, as shown by list")
    show.set_defaults(command=_show)
    return parser


def _run(args: argparse.Namespace) -> int:
    override = sampling_override(args.count, args.duration, args.frequency)
    with AmmeterTestFramework(args.config, override, args.simulate_fault) as framework:
        settings = framework.settings
        # Look up every name first, so that a wrong one stops the command
        # before anything is measured.
        specs = [framework.ammeter(name) for name in args.ammeter or settings.ammeters]
        if args.simulate_fault is not None:
            print(f"The emulators simulate the fault: {args.simulate_fault}\n")
        all_completed = True
        for spec in specs:
            run = _test(framework, spec)
            print(run_text(run, settings.analysis.statistical_metrics))
            _print_saved(framework.store.runs_dir / run["run_id"])
            all_completed = all_completed and run["status"] == COMPLETED
    return EXIT_OK if all_completed else EXIT_FAILED


def _compare(args: argparse.Namespace) -> int:
    with AmmeterTestFramework(args.config) as framework:
        runs, all_completed = args.run_ids, True
        if not runs:
            specs = list(framework.settings.ammeters.values())
            if len(specs) < 2:   # check before measuring, not after
                raise ConfigError(f"{framework.settings.config_path} defines only {specs[0].name}; "
                                  f"a comparison without run IDs needs at least two ammeters")
            runs = []
            for spec in specs:
                run = _test(framework, spec)
                # Not the whole report: the comparison shows the figures.
                _print_saved(framework.store.runs_dir / run["run_id"])
                runs.append(run)
            all_completed = all(run["status"] == COMPLETED for run in runs)
        comparison = framework.compare(runs)
        print(comparison_text(comparison, framework.settings.analysis.statistical_metrics))
        _print_saved(framework.store.comparisons_dir / comparison["comparison_id"])
    return EXIT_OK if all_completed else EXIT_FAILED


def _test(framework: AmmeterTestFramework, spec: AmmeterSpec) -> Dict:
    """Test one ammeter, after saying so."""
    sampling = spec.sampling
    # flush: show it now, not after the run, when output goes to a pipe.
    print(f"Testing {spec.name}: {sampling.count} samples at {sampling.frequency_hz:g} Hz, "
          f"{sampling.duration_s:g} s...\n", flush=True)
    return framework.run_test(spec.name)


def _print_saved(directory: Path) -> None:
    print(f"Saved in {directory}\n", flush=True)


def _list(args: argparse.Namespace) -> int:
    store = ResultStore(load_settings(args.config).results_dir)
    runs = store.list(name=args.ammeter, type=args.type)
    if runs.empty:
        print(f"No matching runs in {store.runs_dir}")
        return EXIT_OK
    runs["started_at"] = runs["started_at"].dt.strftime("%Y-%m-%d %H:%M:%S UTC")
    print(runs.to_string(index=False, na_rep="undefined", float_format="{:.4g}".format))
    return EXIT_OK


def _show(args: argparse.Namespace) -> int:
    settings = load_settings(args.config)
    run = ResultStore(settings.results_dir).load(args.run_id)
    print(run_text(run, settings.analysis.statistical_metrics), end="")
    return EXIT_OK


# The check also matters on start-up of the emulators: their process imports
# this file again under another name, and must not run the command a second time.
if __name__ == "__main__":
    sys.exit(main())
