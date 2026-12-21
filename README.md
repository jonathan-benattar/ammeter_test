# Ammeter Testing Framework

[![tests](https://github.com/jonathan-benattar/ammeter_test/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/jonathan-benattar/ammeter_test/actions/workflows/tests.yml)

A Python framework that tests three emulated ammeters, Greenlee, ENTES and CIRCUTOR, through one interface. It takes timed readings over TCP, analyses them, saves each run with its metadata, draws plots, and ranks the ammeters by precision.

- **Examiner summary:** [docs/examiner-summary.md](docs/examiner-summary.md), everything in one document
- **Presentation:** [docs/presentation/ammeter-test-framework.pptx](docs/presentation/ammeter-test-framework.pptx)
- **Sample results:** [docs/sample-results/](docs/sample-results/)
- **Specification, design and test plan:** [docs/specs/](docs/specs/ammeter-test-specification.md), [docs/design/](docs/design/ammeter-test-design.md)

## Requirements

- Python 3.11 or later, on Linux, macOS or Windows. Check with `python --version`.
  On macOS the command is usually `python3`. macOS does not include Python 3.11: install it from [python.org](https://www.python.org/downloads/) or with Homebrew (`brew install python@3.12`).
- The libraries in `requirements.txt` (see [Libraries](#libraries)).

## Installation

From the repository root:

```sh
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Usage

Run every command from the repository root.

### Check the emulators: `main.py`

```sh
python main.py
```

Starts the three supplied emulators, prints one reading from each, and exits. Exit code 0 means every ammeter replied.

### Test ammeters: `python -m src`

| Command | What it does |
|---|---|
| `python -m src run` | Test every configured ammeter, one after another, and save each run |
| `python -m src run --ammeter entes --count 200 --frequency 50` | Test one ammeter with other sampling settings |
| `python -m src run --simulate-fault intermittent` | Make the emulators answer with faults, to show the error handling |
| `python -m src compare` | Test every ammeter, then rank them by precision |
| `python -m src compare RUN_ID RUN_ID ...` | Rank runs that are already saved; needs no emulators |
| `python -m src list [--ammeter NAME] [--type TYPE]` | List the saved runs, oldest first |
| `python -m src show RUN_ID` | Show the report of a saved run |

`python -m src COMMAND --help` lists each command's options. Every command accepts `--config PATH` to use another configuration file.

Sampling takes any two of `--count`, `--duration` (seconds) and `--frequency` (Hz); the third is calculated. Fault modes for `--simulate-fault` are `none`, `empty`, `garbage`, `non_finite`, `delay` and `intermittent`.

**Exit codes**, for both `main.py` and `python -m src`: 0 success; 1 a reading failed, a run was aborted, or a run cannot be loaded; 2 invalid configuration or arguments, including a port already in use.

### Results

Each run is saved in `results/runs/<run_id>/`, for example `results/runs/20261221T100308Z-entes-e84fd9/`:

| File | Content |
|---|---|
| `run.json` | metadata (ammeter, time, sampling settings, environment), statistics, timing and error counts |
| `readings.csv` | one row per sample: scheduled and actual time, lateness, value or error |
| `report.md` | the readable report |
| `plots/*.png` | time series, histogram and timing plots |

Comparisons are saved in `results/comparisons/<comparison_id>/`, with `comparison.json`, `comparison.csv`, `report.md` and the box plot and robust CV plots. Logs go to `results/logs/`. The `results/` folder is not committed to Git; [docs/sample-results/](docs/sample-results/) holds a committed example.

### From Python

```python
from src.testing.test_framework import AmmeterTestFramework

if __name__ == "__main__":       # needed: the emulators start in a new Python process
    with AmmeterTestFramework() as framework:       # reads config/config.yaml
        runs = [framework.run_test(name) for name in ("greenlee", "entes", "circutor")]
        comparison = framework.compare(runs)
    print(runs[0]["statistics"]["mean"], comparison["outcome"], comparison["winner"])
```

Save it in the repository root and run it from there, for example as `python my_test.py`.

`run_test()` returns a dictionary with the same structure for every ammeter. `framework.store.load(run_id)` loads a saved run, and `framework.store.list()` returns the saved runs as a pandas `DataFrame`.

## Configuration

Everything is set in [config/config.yaml](config/config.yaml): the ammeters (port, command, type, method, host), the sampling settings, the request timeout, whether the framework starts the emulators, the reliability settings, the plots, the results folder and the log level. Its comments explain each setting.

- Adding an ammeter of an existing type, on another port, needs only a new entry under `ammeters:`.
- Sampling: set any two of `measurements_count`, `total_duration_seconds` and `sampling_frequency_hz`. An ammeter can have its own `sampling:` block.
- Use ASCII characters only in this file, including comments. It is read in the system's default encoding, which on Windows is not UTF-8.

## Ammeters

| Ammeter | Port | Command | Measurement method |
|---|---|---|---|
| Greenlee | 5000 | `MEASURE_GREENLEE -get_measurement` | Ohm's law: I = V / R, with voltage 1 to 10 V and resistance 0.1 to 100 Ω |
| ENTES | 5001 | `MEASURE_ENTES -get_data` | Hall effect: I = B × K, with field 0.01 to 0.1 T and calibration factor 500 to 2000 |
| CIRCUTOR | 5002 | `MEASURE_CIRCUTOR -get_measurement` | Rogowski coil integration: I = ∫V dt, over 10 voltages of 0.1 to 1.0 V and a time step of 1 to 10 ms |

## Comparing the ammeters

The ammeters work at very different scales, from about 0.03 A to 70 A, so they are compared by relative spread. Each is ranked by its **robust coefficient of variation**, 1.4826 × MAD / |median|, which a few extreme readings barely move; lowest is most precise. A bootstrap gives a 95% confidence interval for each value. The top ammeter is named the winner only if its interval is clear of the second one's; otherwise the report says there is no clear winner.

![Comparison report](docs/presentation/screenshots/compare.png)

In the [sample results](docs/sample-results/README.md), CIRCUTOR is the most reliable.

The emulators provide no true current, so only precision can be assessed, not accuracy. Each reading is a new random value, so the ranking describes the emulators, not the real products.

## Project structure

```text
main.py                 starts the emulators and prints one reading from each
Ammeters/               the supplied emulators, the client that queries them, and the launcher
src/                    the testing framework (python -m src)
  testing/              the framework, the ammeter interface and the sampler
  analysis/             statistics and reliability ranking
  results/              data model and result store
  reporting/            text reports and plots
  simulation/           fault-injecting emulator
  utils/                configuration, logging, console output
config/config.yaml      the configuration
tests/                  tests of the framework itself (pytest)
docs/                   specification, design, test plan, examiner summary, sample results, presentation
examples/run_tests.py   supplied example; outdated, do not use
```

`src/testing/` is the framework that tests ammeters; `tests/` holds the tests of the framework.

## Running the tests

```sh
pytest                  # every test, about a minute
pytest -m "not slow"    # skip the real-time and long tests
```

The tests use free ports chosen by the operating system, so they do not clash with running emulators. GitHub Actions runs them on Linux, macOS and Windows, with Python 3.11 and the newest Python, for every pull request.

## Libraries

All are in `requirements.txt`. The six supplied entries are unchanged; pytest was added.

| Library | Used for | Version tested |
|---|---|---|
| PyYAML | reading `config.yaml` | 6.0.5 |
| numpy | statistics; seeded random generator for the bootstrap | 2.4.6 |
| scipy | median absolute deviation and bootstrap | 1.17.1 |
| pandas | readings CSV, run list, comparison table | 3.1.2 |
| matplotlib | drawing and saving the plots | 3.11.2 |
| seaborn | histogram and box plot | 0.13.2 |
| pytest | the tests (added) | 9.2.0 |

matplotlib 3.11 warns that an option seaborn uses for box plots (`vert`) will be removed in matplotlib 3.13. The tests show this warning. If a later matplotlib breaks the comparison box plot before seaborn is updated, install `"matplotlib<3.13"`. The comparison and its other plots are still saved if a plot fails.

## Troubleshooting

- **Port already in use** (exit code 2, with a message naming the port). Another program, or emulators left running, use that port. On macOS, port 5000 is often taken by AirPlay Receiver. Either change the ports in `config/config.yaml` (or pass another file with `--config`), or turn off AirPlay Receiver in System Settings > General > AirDrop & Handoff.
- **`ModuleNotFoundError: No module named 'src'`**. Run the commands from the repository root.
- **Details of a failure** are in the log files in `results/logs/`.
