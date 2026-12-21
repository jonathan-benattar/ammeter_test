# Ammeter Testing Framework: Design

**Status:** Approved on 2026-12-20. On 2026-12-21, during M3: the CV formulas (Q14), the `undefined_reasons` and `duration_s` entries of `run.json`, how the result store handles missing or damaged runs, and the steps for adding a statistic updated. On 2026-12-21, during M4: what a run report always shows (3.9), command-line sampling values and `--config` (3.12), how the emulator process ends and how characters that UTF-8 cannot write are shown (3.3), the constructor's `sampling` argument (3.5), what is logged when something fails (3.11 and section 4), the logs CI uploads (D12), the steps for adding an ammeter or a statistic (3.2 and section 8), `src/utils/console.py` (section 2), where a report shows the status and what happens if a report cannot be made (3.8, 3.9 and section 4), commands kept exactly as written (section 5), one log file per test (3.11), and the check of the results directory before measuring (3.8 and section 4) updated. On 2026-12-21, during M5: when the rounding warning is shown (3.1), `Comparison` (3.6), which runs `compare` accepts and what it returns (3.5), intervals without finite limits and a missing seed (3.7), the content of `comparison.json` and how comparisons are saved (3.8), the layout of the comparison report (3.9), the exit codes of `compare` (3.12), and the error tree and table (section 4) updated. On 2026-12-21, during M6: how a simulated fault is started, how long a late reply is and the seed (3.3, 3.5, 3.10 and section 6), what happens if plots cannot be drawn (3.8 and section 4), what the plots show and when their libraries are loaded (3.9 and D8), and the steps for adding a plot or a fault (section 8) updated. On 2026-12-21, during M7: the CI step that prints the timing figures (D12) and the presentation (section 2) added, and the CI timing limits (D12) set from those figures. On 2026-12-22: the logarithmic histogram and the cut timing axis (3.9) added.

**Based on:** the approved [specification](../specs/ammeter-test-specification.md). Requirements are referred to by their IDs there. Decisions made in this document are numbered D1, D2, and so on. The test plan is in a separate document: [test-plan.md](test-plan.md).

**Guiding rules** (specification, Q10 and Q11):

- Do not change the existing logic of the supplied code, except to fix a bug. New code may be added to existing files where it belongs.
- Keep the supplied dependencies, and use them where they fit instead of writing the same thing by hand. Any new package is added to `requirements.txt`.
- Supported platforms are Linux, macOS and Windows.

## 1. Overview

The framework runs on the analysis computer. For each configured ammeter it takes a series of timed readings over TCP, analyses them, saves the run with its metadata, and reports the results. A comparison step ranks the ammeters by precision.

```mermaid
flowchart LR
    CFG["config.yaml"] --> LOAD["Config loader<br>and validator"]
    LOAD --> FW["AmmeterTestFramework"]
    CLI["Command line<br>python -m src"] --> FW
    FW --> HOST["Emulator launcher<br>(optional)"]
    HOST -.starts.-> EMU["Emulators<br>Greenlee, ENTES, CIRCUTOR"]
    FW --> SAMP["Sampler"]
    SAMP --> AM["Ammeter interface<br>(TcpAmmeter)"]
    AM <-->|TCP| EMU
    SAMP --> RUN["TestRun<br>(readings + timing)"]
    RUN --> ANL["Analysis<br>statistics, consistency"]
    ANL --> STORE["Result store<br>results/runs/&lt;run_id&gt;/"]
    ANL --> REP["Reporting<br>console, Markdown, plots"]
    STORE --> CMP["Comparison<br>ranking, bootstrap CI"]
    CMP --> REP
```

Each box is a separate module with one job. Analysis and reporting are pure functions of the data they receive, so they can be tested without sockets, clocks or files.

## 2. Package layout

New files are marked *new*. Supplied files whose existing code changes are marked *changed*; supplied files that only gain new code, with their existing code untouched, are marked *added*. Section 6 gives the reason for each.

```text
main.py                         changed: ports and commands from config.yaml, wait until ready, UTF-8 output
Ammeters/
    base_ammeter.py             changed: SO_REUSEADDR except on Windows (Q7)
    Circutor_Ammeter.py         changed: command without the extra "-current" (Q2)
    Greenlee_Ammeter.py, Entes_Ammeter.py   comments only (CON-5)
    client.py                   changed: request_current_from_ammeter() returns the value, times out, raises clear errors (D11)
    launcher.py                 new: starts emulators and waits until they accept connections
src/
    __init__.py                 new: makes src a regular package
    __main__.py                 new: command line, "python -m src"
    errors.py                   new: exception hierarchy
    testing/
        test_framework.py       changed: missing import added, run_test() implemented, run_all() and compare() added
        ammeter.py              new: Ammeter interface; TcpAmmeter, which calls the supplied client
        sampler.py              new: timed sampling
    analysis/
        statistics.py           new: ANL-1 statistics and BON-2 consistency figures
        reliability.py          new: bootstrap confidence intervals and ranking
    results/
        models.py               new: TestRun, Sample, Comparison data classes
        store.py                new: saving, loading, listing runs
    reporting/
        text.py                 new: console and Markdown reports
        plots.py                new: plots (matplotlib and seaborn)
    simulation/
        faults.py               new: fault-injecting emulator for BON-7
    utils/
        config.py               added: load_settings() and settings classes; load_config() unchanged
        logger.py               changed: handlers and level
        console.py              new: UTF-8 output, used by main.py and the command line
        Utils.py                unchanged: its purpose is obvious, so it needs no comments
config/config.yaml              changed: working values
requirements.txt                added: pytest; supplied entries unchanged (section 7)
pytest.ini                      new: test settings, including the repository root on the import path
.github/workflows/tests.yml     new: runs the tests on Linux, macOS and Windows for each pull request (D12)
tests/                          new: tests of this framework (see test-plan.md)
docs/design/                    new: this document and the test plan
docs/sample-results/            new: committed sample output (DEL-3)
docs/examiner-summary.md        new: the summary for the examiner (DEL-5)
docs/presentation/              new: slides for the examiner, with screenshots and a chart (DEL-5)
README.md                       changed: correct file names, usage (DEL-2)
```

`src/testing/` holds the framework that tests ammeters. `tests/` holds the tests of the framework itself. The two names are close, so the README will explain the difference.

## 3. Components

### 3.1 Configuration (`src/utils/config.py`)

The supplied `load_config(path)` is kept unchanged and still reads the YAML. A new `load_settings(path, override)`, added to the same file, calls it, validates the result and returns frozen data classes (`Settings`, `SamplingSettings`, `AmmeterSpec`, and so on). The rest of the code reads only these classes, never the raw dictionary. The optional `override` holds the sampling values from the command line (section 3.12).

Validation collects every problem before raising, so the user sees all of them at once. Each message names the YAML path, for example `testing.sampling.sampling_frequency_hz: must be a positive number, got -5`. It raises `ConfigError` (ERR-1).

**Resolving the sampling settings (SAMP-1 to SAMP-3, Q3, Q6).** Samples are taken at times `0, T, 2T, ...`, where `T = 1 / frequency`, and each sample owns one interval, so `duration = count / frequency`.

| Set in config | Result |
|---|---|
| count and frequency | duration = count / frequency |
| count and duration | frequency = count / duration |
| duration and frequency | count = duration × frequency, rounded down to a whole number (Q9). If it had to be rounded, a warning gives the requested and the actual duration, for example "2.5 s at 3 Hz gives 7.5 samples; taking 7 samples, 2.333 s". The framework shows it once, when it first takes samples; `list`, `show` and a comparison of stored runs, which take none, do not. |
| all three | Accept if they agree within 1e-9 relative; otherwise reject and show all three values. |
| fewer than two | Reject (Q6). |

Further rules: count is an integer of at least 2, because a sample standard deviation needs two values; this also applies after rounding down. A product within 1e-9 of a whole number is treated as that whole number, so that 0.3 s × 10 Hz (2.9999999999999996 in floating point) gives 3 samples, not 2. Duration and frequency are positive and finite. Each ammeter may override the global sampling block; the override is resolved with the same rules. Keys in the override replace the same keys of the global block and the others are kept, so `measurements_count: 20` alone keeps the global frequency; a key set to `null` in the override removes the global value.

The resolved values, not the raw ones, are stored in each run's metadata (RES-2).

A relative configuration path, including the default `config/config.yaml`, is resolved from the repository root, not from the current directory, so the framework works wherever it is started from. The constructor does this in a new line before the supplied `self.config = load_config(config_path)`, which stays unchanged. A relative `results_dir` is resolved from the repository root in the same way.

### 3.2 Ammeter interface (`src/testing/ammeter.py`, `Ammeters/client.py`)

This is the unified interface (API-1). The framework sees every ammeter through one small protocol:

```python
class Ammeter(Protocol):
    name: str            # "greenlee"
    method: str          # "Ohm's law"
    def read(self) -> float: ...   # one reading in amperes, or raises AmmeterError
```

`TcpAmmeter` implements it for the three emulators, using the host, port, command and timeout from the configuration. Each `read()` calls the supplied client function, fixed:

```python
def request_current_from_ammeter(port: int, command: bytes,
                                 host: str = "localhost",
                                 timeout: float = 1.0) -> float
```

It connects, sends the command, reads until the emulator closes the connection, and parses the reply as a finite number, which it returns. If anything goes wrong it raises a typed error (section 4). The two new parameters have defaults, so the supplied call style `request_current_from_ammeter(5000, b'...')` still works.

**IPv4 addresses are tried first.** The supplied emulators listen on IPv4 only (`AF_INET`). Windows resolves `localhost` to the IPv6 address `::1` first, and when nothing listens there, Windows retries the refused connection for about a second before giving up. Trying the addresses in the order the resolver returns them would therefore spend most or all of the 1-second timeout on `::1`, and on Windows every reading could fail with a timeout. The client's `open_connection()` sorts IPv4 addresses first and keeps the rest, so an IPv6-only ammeter still works; the timeout covers all the attempts together. The launcher (section 3.3) connects the same way, so its checks see what the client sees.

**D11. The supplied client function is fixed, not duplicated.** As supplied, `request_current_from_ammeter` prints the reply but does not return it, has no timeout, and does not report errors in a way a caller can act on. It cannot do what the framework needs, so it is treated as a bug (specification, section 8) and fixed in place: there is one client, used by both `main.py` and the framework. The function no longer prints, because the framework calls it for every sample; `main.py` prints the value it returns, in the same wording as before (`Received current measurement from port 5000: ... A`), and prints the error message if a request fails.

**Adding an ammeter** that speaks the same protocol needs only a new entry in `config.yaml` (BON-8). A device with a different protocol needs a new class with a `read()` method, and `AmmeterTestFramework` must create it in place of `TcpAmmeter`; the sampling, analysis, storage and reports do not change.

### 3.3 Emulator launcher (`Ammeters/launcher.py`)

- `EMULATOR_CLASSES`: maps the ammeter `type` in the configuration (`greenlee`, `entes`, `circutor`) to the emulator classes. Used by the framework.
- `check_ports_free(host, ports)`: tries to connect to each port, and raises `ConfigError` naming any port where something already answers. Used by both `main.py` and the framework, before they start the emulators.
- `wait_until_ready(host, ports, timeout, still_running)`: tries to connect to each port until all accept or the timeout expires. The optional `still_running` tells it whether the emulators' process still exists, so that it can give up at once if not. This replaces the fixed 5-second sleep (Q7). A probe connection sends nothing, so the emulator closes it without measuring. Used by both `main.py` and the framework.
- `EmulatorProcess(emulators, log_path, fault, delay_s)`: runs emulators in a child process, with `start()` and `stop()` (D1, below). The optional `fault` makes them simulate a fault (section 3.10). Used by the framework only.

**D1. The framework starts the emulators in a separate process.** When `emulators.start` is true, the framework starts one child process (Python `multiprocessing`, which works on Linux, macOS and Windows) that runs all configured emulators in threads. The child's output goes to `results/logs/emulators.log`, written as UTF-8 (see "Output is written as UTF-8" below). It is started once, when the first run needs it, and stopped when the framework is closed (at the end of the command, or when a `with AmmeterTestFramework(...)` block ends), so a comparison of three ammeters starts the emulators only once. The child process also ends by itself if the program that started it is killed, or ends without closing the framework, so the ports are not left in use. Because the child is a new Python process, a script that uses the framework must do so under `if __name__ == "__main__":`.

Before starting the emulators, the framework calls `check_ports_free`. If something already answers on a port (for example `main.py` still running), it stops with an error instead of starting anyway; otherwise `wait_until_ready` would succeed against the other program, and the run would measure the wrong thing.

*Why:* the emulators print several lines for every reading. In the framework's own process this output would bury the report. A separate process also behaves more like a real device: the framework reaches it only over TCP. When `emulators.start` is false, the framework connects to ammeters that are already running, which is how it would work with real hardware.

`main.py` keeps the supplied approach (threads in its own process), its three `run_*_emulator` functions and the supplied client, and prints each reading, because SETUP-1 asks it to. It always runs the three supplied ammeters, Greenlee, ENTES and CIRCUTOR; any other ammeters in the configuration are for the framework and are ignored here. Its changes:

- **Ports and commands come from `config.yaml`** (Q1), read with the supplied `load_config()`, from the `greenlee`, `entes` and `circutor` entries under `ammeters:`. The defaults are written in `main.py`: ports 5000, 5001 and 5002 and the three documented commands. A default is used for any value the configuration leaves out, so `main.py` still works with a partial configuration. If the configuration file is missing, all defaults are used and a message says so. If the file cannot be read or is not valid YAML, a port it gives is not a whole number from 1 to 65535, a command is empty, is not text or contains a character that UTF-8 cannot write, or two of the three ammeters share a port, `main.py` stops with a clear message. It does not apply the framework's full validation, so a sampling setting it does not use cannot stop it. It ignores `host`, because the emulators it starts always listen on `localhost`.
- Each `run_*_emulator` function takes its port as an argument instead of a fixed number (the fixed numbers were the wrong ports, section 8 of the specification).
- `--config PATH` chooses another configuration file. The default is `config/config.yaml`.
- The three request lines are uncommented, and each returned value is printed (D11).
- Before starting the emulators, `main.py` calls `check_ports_free`, as the framework does. If one is taken, it stops with a message naming the port and how to change it. On macOS, port 5000 is often taken by AirPlay Receiver; without this check, `SO_REUSEADDR` can let the emulator start beside it instead of failing clearly.
- The fixed sleep becomes `wait_until_ready` (Q7), with a timeout of 10 seconds, the same as the framework's default. `main.py` does not read the `emulators:` section, so this value is fixed in `main.py`.
- **Output is written as UTF-8.** The Greenlee emulator prints `Ω`. On Windows, when output goes to a pipe or a file, Python's default encoding is cp1252, which has no `Ω`, so the `print` raises an error and the emulator's server thread stops (specification, section 8). `main.py` therefore switches its standard output and standard error to UTF-8 when it starts (`sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")`). A character that UTF-8 cannot write, which Python puts in a path it could not decode, is shown as an escape code, so that an error message naming the path does not itself fail; the log files do the same. The framework's emulator child process does the same. The emulators themselves are unchanged (Q10).
- **Exit code.** `main.py` exits with code 0 only if it received a reading from all three ammeters. It exits with code 1 if any request fails or the emulators are not ready in time, and with code 2 if the configuration cannot be used or a port is already in use, the same codes as the framework's command line (section 3.12, specification Q13). The CI step that runs `main.py` (D12) relies on this: without it, a run where every request failed would still pass.

### 3.4 Sampler (`src/testing/sampler.py`)

Takes `count` readings from one `Ammeter`, at a fixed interval (SAMP-4).

**D2. Absolute schedule.** Sample `i` is due at `start + i × T`, measured with `time.perf_counter()`. The sampler sleeps until each due time. Because each due time is computed from the start, not from the previous sample, a late sample does not delay the ones after it, and timing error does not build up.

If a reading takes longer than `T`, the next one starts immediately and is recorded as late. Samples are never skipped, so the count is always met. If the ammeter is too slow for the requested frequency, the run's timing figures show it.

After the last sample, the sampler waits until `start + duration`, so the last sample also gets its full interval and the run lasts the configured duration (SAMP-2).

Each sample records:

| Field | Meaning |
|---|---|
| `index` | 0, 1, 2, ... |
| `scheduled_s` | due time, seconds from the start |
| `actual_s` | time the request was sent, seconds from the start |
| `timestamp` | wall-clock time in UTC, ISO 8601 |
| `latency_s` | time from request to reply |
| `value_a` | the reading in amperes, or empty if it failed |
| `error` | the error type and message, or empty |

The run's timing summary gives the mean and maximum lateness (`actual_s - scheduled_s`), the achieved frequency and the total duration.

The clock and sleep functions are passed in, so tests can use a fake clock and check the schedule exactly.

**D9. Failures during a run.** A failed reading is recorded and the run continues. After `max_consecutive_failures` failures in a row (default 3), the run stops with the status `aborted`. This means a single dropped reply does not lose a long run, while an ammeter that is down stops the run quickly.

### 3.5 Framework (`src/testing/test_framework.py`)

`AmmeterTestFramework` keeps its supplied name and constructor. The supplied line `self.config = load_config(config_path)` stays, preceded by a new line that resolves a relative path from the repository root (section 3.1); the constructor also builds the validated `self.settings` from it. An optional second argument, `sampling`, carries the command line's sampling values (section 3.12), and an optional third, `simulate_fault`, a fault mode (section 3.10).

```python
framework = AmmeterTestFramework("config/config.yaml")
run = framework.run_test("greenlee")              # one ammeter -> Dict
runs = framework.run_all()                        # every configured ammeter -> list of Dict
comparison = framework.compare(runs)              # BON-3 to BON-6
old = framework.store.load("20261217T101500Z-greenlee-3fa9c1")
again = framework.compare([old["run_id"], runs[0]])  # stored IDs and run results can be mixed
framework.close()                                 # stops the emulators; a "with" block does this too
```

`compare` works on runs, not on ammeter types. Comparing one run of each type gives the ranking of ammeters that BON-3 to BON-5 ask for. Comparing two runs of the same type, such as today's and last week's, is the historical comparison RES-3 asks for. If the runs used different sampling settings, the report says so, because the figures are then less comparable. Fewer than two runs, or the same run given twice, is a `ConfigError`.

`compare` saves the comparison with its report and plots, and returns a dictionary: the content of `comparison.json` (section 3.8) plus the side-by-side table, as a pandas `DataFrame` under `table`.

`run_test` resolves the ammeter's settings, samples, analyses, saves the run, writes its report and plots, and returns the result. It keeps the supplied signature, `run_test(self, ammeter_type: str) -> Dict`: inside, the framework works with a `TestRun` data class, and `run_test` returns `TestRun.to_dict()`. That dictionary is the content of `run.json` (section 3.6) plus the readings, as a pandas `DataFrame` under `readings`. It is exactly what `store.load()` returns for the same run, so fresh and stored runs can be used interchangeably, for example in `compare`.

**D3. Runs of different ammeters are taken one after another, not at the same time.** Each emulator is independent, so running them in parallel would save time, but it would add threads to the timing path and make the timing figures harder to trust. A comparison of three 10-second runs takes 30 seconds, which is acceptable.

### 3.6 Results model (`src/results/models.py`)

One `TestRun` structure for every ammeter type (API-2). Saved as JSON, with a `schema_version` so that the format can change later without breaking older runs.

```json
{
  "schema_version": 1,
  "run_id": "20261217T101500Z-greenlee-3fa9c1",
  "status": "completed",
  "ammeter": {"name": "greenlee", "type": "greenlee", "method": "Ohm's law", "host": "localhost",
              "port": 5000, "command": "MEASURE_GREENLEE -get_measurement"},
  "started_at": "2026-12-17T10:15:00.123456+00:00",
  "finished_at": "2026-12-17T10:15:10.131002+00:00",
  "sampling": {"count": 100, "duration_s": 10.0, "frequency_hz": 10.0,
               "request_timeout_s": 1.0},
  "environment": {"python": "3.11.4", "platform": "Linux-5.15..."},
  "statistics": {"n": 100, "mean": 0.91, "median": 0.11, "std_dev": 2.3,
                 "min": 0.01, "max": 21.4},
  "consistency": {"robust_cv": 1.2, "cv": 2.5, "sem": 0.23, "mad": 0.08},
  "undefined_reasons": {},
  "timing": {"duration_s": 10.0075, "mean_lateness_s": 0.0004, "max_lateness_s": 0.0021,
             "achieved_frequency_hz": 9.99},
  "errors": {"failed_samples": 0, "by_type": {}},
  "samples_file": "readings.csv"
}
```

The figures above are illustrative. `undefined_reasons` gives the reason for each figure under `statistics` or `consistency` that is `null`, for example `{"cv": "the mean is zero"}` (section 3.7). The status is `completed`, `completed_with_errors` (some readings failed) or `aborted`. `RUN_FORMAT`, in the same file, states what each entry holds; the result store checks every `run.json` it reads against it (section 3.8). The name of the computer running the tests is not stored, because results may be committed to the public repository. The ammeter's `host` is stored; the committed sample results use `localhost`.

`Comparison`, in the same file, holds the result of comparing runs: the ranking, the settings used and the side-by-side table (section 3.7). `comparison.json` has its own `schema_version`.

### 3.7 Analysis (`src/analysis/`)

Pure functions over a sequence of readings, built on numpy and scipy from the supplied requirements.

`statistics.py` (ANL-1, BON-2, BON-6):

| Output | Calculation |
|---|---|
| mean, median, min, max | `numpy.mean`, `numpy.median`, `numpy.min`, `numpy.max` |
| std_dev | sample standard deviation, `numpy.std(..., ddof=1)` (n − 1) |
| mad | `scipy.stats.median_abs_deviation` (raw, without scaling) |
| robust_cv | `median_abs_deviation(..., scale="normal")` / \|median\|. The `normal` scale multiplies by 1.482602..., the exact value that section 9.1 rounds to 1.4826. |
| cv | std_dev / \|mean\| |
| sem | std_dev / √n |

Only successful readings are used. When a figure is undefined (fewer than two readings, a median or mean of zero, or readings so large that the calculation overflows) it is stored as `null`, with the reason under `undefined_reasons`, and the report says why, instead of failing or dividing by zero. The two CVs divide by the absolute value of the median or mean (specification, Q14): a reversed current would otherwise give a negative CV, which would rank as the most reliable.

`reliability.py` (BON-3 to BON-5), following section 9.1 of the specification:

1. For each run, compute a bootstrap confidence interval for the robust CV with `scipy.stats.bootstrap`: `bootstrap_resamples` resamples (default 2000), the configured `confidence_level` (0.95 by default, section 9.1), and the `percentile` method, which takes the percentiles of the resampled values that enclose that share of them: at 95%, the 2.5th and 97.5th. The percentile method is used instead of scipy's default (BCa) because BCa can fail when many resamples give the same value, which happens with a median-based statistic on small runs.
2. Rank the runs by robust CV, lowest first.
3. If the top two intervals overlap, report "no clear winner". Otherwise name the top ammeter and its measurement method. When the comparison holds more than one run of the same ammeter (a historical comparison, RES-3), the verdict also gives the run ID.

Each run's interval is calculated with its own random generator, started from the same seed, so it does not depend on which other runs are compared. A resample whose median is zero has no finite robust CV; it counts as larger than any other. If there are so many of them that an end of the interval is not a finite number, the run is still ranked, but its interval is reported as undefined, and if it is one of the top two there is no clear winner.

A run whose robust CV is undefined (see `statistics.py` above), for example an aborted run with fewer than two good readings, appears in the comparison with the others, but is not ranked; the report gives the reason. If fewer than two runs can be ranked, the report says that no ranking is possible, and names no winner.

The bootstrap seed is set in the configuration, passed to scipy as a seeded numpy random generator, and stored in the comparison, so a comparison can be reproduced exactly. If the configuration sets no seed, the framework chooses one at random and stores it.

The side-by-side comparison table (BON-3) is a pandas `DataFrame` with one row per run. It is saved as `comparison.csv`, and the comparison report shows its main columns (section 3.9).

### 3.8 Result store (`src/results/store.py`)

```text
results/
    runs/<run_id>/
        run.json          metadata, statistics, timing (section 3.6)
        readings.csv      one row per sample (section 3.4)
        report.md         human-readable report
        plots/*.png       if plots are enabled
    comparisons/<comparison_id>/
        comparison.json   the run IDs compared, bootstrap settings and seed, outcome, winner,
                          ranking with intervals, runs not ranked and why
        comparison.csv    the side-by-side table
        report.md
        plots/*.png
    logs/
```

**D4. Run IDs** have the form `20261217T101500Z-greenlee-3fa9c1`: the UTC start time, the ammeter name and 6 random hexadecimal digits from `secrets.token_hex`. They sort by time, can be read at a glance, contain no characters that Windows forbids in file names (ammeter names are limited to letters, digits, `_` and `-`, section 5), and do not depend on a counter file that could be damaged. Random digits alone do not guarantee uniqueness, so the store also checks: if a directory with the ID already exists, a new random part is drawn (RES-1). Creating the temporary directory (D5) reserves the ID, so two programs saving at the same moment cannot take the same one. After 100 IDs in a row that are already taken, the save fails with an error instead of trying forever. Comparison IDs use the same form with the time of the comparison, and `compare` in place of the ammeter name.

**D5. Saving is all or nothing.** A run is written to a temporary directory `results/runs/.tmp-<run_id>/` and then renamed to its final name with `os.rename`, which refuses to replace an existing run. On Linux and macOS the rename is atomic; on Windows it is a single move within the same folder, which in practice either happens or not. If anything fails before the rename, the temporary directory is deleted and earlier runs are untouched. The report and the plots are the exceptions: if one of them cannot be made, the run is saved without it, with a warning, because the readings cannot be taken again, while a report (`python -m src show`) and plots (`draw_run_plots()` in `src/reporting/plots.py`) can be made from the saved run at any time. A comparison is saved in the same way, under `results/comparisons/`; if its report or plots cannot be made, comparing the same runs again makes new ones. When listing runs, the store ignores directories that start with `.tmp-`; such a directory can only be left behind if the process is killed mid-save.

Before measuring, the framework calls `check_usable()`, which creates and removes an empty directory in `results/runs/`. A directory that cannot be used is then reported at once, not after a long run whose readings would be lost.

**D6. Files, not a database.** JSON and CSV can be opened by anyone, including the examiner, without tools, and Git shows changes to them line by line. SQLite (also in the standard library) would make queries faster, but the expected volume, tens to hundreds of runs, is small enough to scan.

`readings.csv` is written and read with pandas (`DataFrame.to_csv` and `read_csv`).

Retrieval (RES-3): `store.load(run_id)` returns the run's dictionary, with its readings as a pandas `DataFrame` under `readings`. `store.list(name=None, type=None, since=None)` returns a `DataFrame` with one row per stored run (ID, ammeter name and type, start time, sample count, status, mean, robust CV), oldest first, which can be sorted and filtered directly. A run that cannot be read is skipped with a warning, so that one damaged run does not hide the others. `since` is a date or a time, taken as UTC unless it gives a time zone. `load` accepts only text in the form of a run ID, so it cannot read files outside `results/runs/`, and it raises `ResultStoreError` if the run is missing or damaged: when an entry of `run.json` is missing or of the wrong kind (section 3.6), or when `readings.csv` is cut off or does not hold the number of samples that `run.json` gives. `framework.compare(run_ids)` compares stored runs, not just fresh ones.

**D7. `results/` is not committed.** It is added to `.gitignore`. A chosen set of sample results is copied to `docs/sample-results/` and committed (DEL-3).

### 3.9 Reporting (`src/reporting/`)

`text.py`: a console summary after each run, printed by the command line, and the Markdown report, saved together with the run (D5). Every run report gives the run's status directly under its title, so that an aborted run is noticed before its figures are read, and then has the same sections in the same order (API-2): ammeter, sampling settings, statistics, consistency, timing, errors, and the accuracy limit from section 9.1. The mean is always shown with its standard uncertainty, for example `0.912 ± 0.230 A`, as section 9.1 requires. The mean and the consistency figures appear in every report, whatever `statistical_metrics` chooses, because BON-2 asks for them. The comparison report gives the verdict (BON-5), or the statement that no ranking is possible, directly under its title. Below it, two tables show all ammeters side by side, one row per run (BON-3): the runs (type, status, readings, sampling settings, run ID) and their figures, in which the mean, with its standard uncertainty, and the CVs always appear, as in a run report. Then come the ranking with intervals and the confidence level they use, any runs that are not ranked and why, and the accuracy and emulator limits stated in plain words (BON-4). The console shows the same report. `comparison.csv` holds all the figures in one table.

`plots.py` (BON-1):

| Plot | Shows |
|---|---|
| Time series | readings against time, with failed readings marked |
| Histogram | distribution of readings, with a density curve, and mean and median marked. It has at most 60 bars, because a few extreme readings would otherwise ask for thousands. The axis is logarithmic, and says so, if every reading is above zero and they span more than 20 times their interquartile range, as Greenlee's long tail does; otherwise almost every reading would fall in the first bar. |
| Normalised box plot | all ammeters on one axis, each reading divided by that ammeter's median. The ammeters range from about 0.03 A to 70 A, so raw values cannot share an axis. The axis is logarithmic, and says so, if all values are positive and the largest is more than 20 times the smallest; otherwise a few extreme readings would squeeze every box into a line. A run whose median is zero or undefined is named under the plot instead. |
| Robust CV with intervals | the ranking as points with bootstrap error bars at the configured confidence level, so the reader can see whether the intervals overlap. Runs that are not ranked are named under the plot. |
| Timing | lateness of each sample, and the mean, to show that timing error does not build up. If the latest sample is more than 5 times later than the 99th percentile, the axis ends at twice that percentile (or higher, to keep the mean in view), and the later samples are marked along the top, with their number and the largest lateness; otherwise a few late samples would flatten all the others against the time axis. |

The time series, histogram and timing plots belong to a run, and the other two to a comparison. Each is saved as `plots/<plot type>.png` with the run or comparison. If nothing can be shown, for example because every reading failed, the plot says so. In a comparison, runs are labelled with the ammeter's name, or with the run ID if an ammeter has more than one run.

**D8. Plots use matplotlib and seaborn from the supplied requirements.** seaborn draws the statistical plots (histogram with a density curve, box plot with the individual readings overlaid), and matplotlib draws the rest and saves every figure. The figures are made with matplotlib's `Figure` class instead of `pyplot`, so they are always written with the non-interactive `Agg` backend: no window is opened, no display is needed, and the settings of a program that uses the framework do not change. The two libraries take about half a second to load, so they are loaded only when a plot is drawn, not by `list` and `show`.

### 3.10 Error simulation (`src/simulation/faults.py`)

BON-7. `FaultyEmulator` serves on a port like a real emulator and wraps a real one, using its command and `measure_current()`. Its fault mode is set when it starts:

| Mode | Behaviour | Expected error |
|---|---|---|
| `none` | behaves like the wrapped emulator | none |
| `empty` | closes the connection without replying | `EmptyReplyError` |
| `garbage` | replies with text that is not a number | `InvalidReplyError` |
| `non_finite` | replies `nan` or `inf` | `InvalidReplyError` |
| `delay` | waits longer than the client timeout before replying | `AmmeterTimeoutError` |
| `intermittent` | applies one of the faults above to a set fraction of requests, from a seeded random generator | mixed; run status `completed_with_errors` |

An unreachable ammeter needs no server: the test uses a port where nothing listens, and expects `AmmeterUnreachableError`. An invalid configuration is tested by loading bad YAML files.

The supplied emulator's `start_server()` is a single loop with no hooks, so `FaultyEmulator` has its own short server loop instead of changing the supplied base class (CON-1). Tests start it directly. The command line can also start it with `--simulate-fault MODE`, to show the error handling working end to end. The fault then applies to every ammeter in the run: each is served by a `FaultyEmulator` wrapping its own emulator, on its configured port. This needs the framework to start the emulators, so `--simulate-fault` with `emulators.start: false` is an argument error (exit code 2). The mode is shown on the console and written to the logs; `run.json` does not record it. A late reply comes after 1.25 times the request timeout: late enough to be an error, and soon enough that the emulator, which serves one request at a time, can answer the next one. `intermittent` affects about 30% of requests, with a fixed seed, so that the demonstration can be repeated; with the default settings it gives every kind of error, and the run still finishes. A long run may be aborted, because three failures in a row become likely.

### 3.11 Logging (`src/utils/logger.py`)

The supplied `TestLogger` builds the log file name but never attaches it, so nothing is written. The fix adds a few lines to `_setup_logger`: a file handler on the file name it already builds (`results/logs/<timestamp>_<name>.log`), opened with `encoding="utf-8"` so that the log is UTF-8 on every system (D13), a console handler that shows warnings and errors only (not those logged with a traceback, which are for the file), and a level, taken from a new optional `level` argument of `TestLogger` (default `INFO`, set from `logging.level` in the configuration). The handlers are added only once per logger name, so creating the logger twice does not duplicate every line. A new `close()` method closes the log file; the framework calls it after each test, so that each test has its own file, in the directory that is current when it starts. Everything else in the file stays as supplied, including the fixed `results/logs` folder.

### 3.12 Command line (`src/__main__.py`)

Uses `argparse` from the standard library. Like `main.py`, it switches its standard output and standard error to UTF-8 when it starts, so that reports containing characters such as `√` can be printed on Windows when the output goes to a pipe or a file (section 3.3).

```text
python -m src run [--ammeter NAME ...] [--count N] [--duration S] [--frequency HZ]
                  [--config PATH] [--simulate-fault MODE]   # no --ammeter: every ammeter
python -m src compare [RUN_ID ...]     # no IDs: take a fresh run of every ammeter
python -m src list [--ammeter NAME] [--type TYPE]
python -m src show RUN_ID
```

Every command accepts `--config PATH`, because the configuration says where the results are.

Values given on the command line replace those in the configuration for that run only and go through the same validation. If any of `--count`, `--duration` and `--frequency` is given, the command-line values replace the configuration's whole sampling block, so the rules of section 3.1 (any two) apply to them alone and they cannot conflict with values in the file. They also replace the sampling override of a single ammeter. Exit codes: 0 every run completed with no failed readings; 1 any run was aborted or had failed readings (`completed_with_errors`), or another error stopped the command (for example the emulators did not start, or a run could not be saved) or the user stopped it with Ctrl+C, so that a script calling the framework notices; 2 invalid configuration or arguments, including a port already in use. A run ID that `show` cannot find, or text that is not a run ID, gives 1: both mean that the run cannot be loaded. `compare` follows the same rules. Without run IDs, it exits with 1 if any of the runs it took had failed readings. With run IDs it takes no readings, so stored runs with failed readings do not change the exit code; the report shows their status. One run ID, a repeated one, or a configuration with only one ammeter when no IDs are given, gives 2. The exit code does not depend on the verdict: "no clear winner" is a valid result.

## 4. Error handling (ERR-1)

All framework errors derive from one base class in `src/errors.py`, so a caller can catch all of them in one place or each one separately.

```text
AmmeterTestError
├── ConfigError
├── AmmeterError
│   ├── AmmeterUnreachableError    connection refused, host unknown or malformed
│   ├── AmmeterTimeoutError        no reply within request_timeout_s
│   ├── EmptyReplyError            connection closed with no data
│   └── InvalidReplyError          not a number, or nan or inf
└── ResultStoreError               cannot save or load a run, or save a comparison
```

| Situation | Detected in | What happens |
|---|---|---|
| Invalid or missing configuration | config loader, at start | `ConfigError` listing every problem; nothing runs; exit code 2 |
| A port is already in use when the framework is to start the emulators | launcher | `ConfigError` naming the port and suggesting `emulators.start: false` to use the running ammeters |
| Emulators do not start in time, or their process ends early | launcher | `AmmeterUnreachableError` naming the ports that are not ready; if the process has ended, at once instead of after the timeout |
| One reading fails | sampler | recorded in the sample; run continues |
| Several readings in a row fail | sampler | run stops with status `aborted`; the readings so far are saved |
| The results directory cannot be used | store, before measuring | `ResultStoreError`; nothing is measured |
| Saving fails | store | `ResultStoreError`; the temporary directory is removed; earlier runs untouched |
| A stored run is missing or damaged | store | loading it raises `ResultStoreError` naming the run; listing skips it with a warning |
| Fewer than two runs to compare, or the same run twice | framework | `ConfigError`; nothing is saved; exit code 2 |
| The report cannot be made | store | warning naming the run or comparison and the cause; it is still saved |
| A plot cannot be drawn | reporting; the store, if no plot can be started | warning naming the plot and the run or comparison; it is still saved, with its other outputs |

Each message says which ammeter, port or file was involved and what was expected, for example: `greenlee (localhost:5000): no reply within 1.0 s`. The client knows only the host and port, so its messages give those (`localhost:5000: no reply within 1.0 s`); `TcpAmmeter` adds the ammeter's name in front. The underlying exception is kept as the cause (`raise ... from err`). An error that stops a run, or Ctrl+C, is written to the log with its cause; for a failed reading, the log and `readings.csv` hold the message, which describes the cause, so that nothing is logged during the timed sampling.

## 5. Configuration file

```yaml
testing:
  sampling:                      # set any two (Q3, Q6)
    measurements_count: 50
    total_duration_seconds: null
    sampling_frequency_hz: 10
  request_timeout_seconds: 1.0
  max_consecutive_failures: 3

emulators:
  start: true                    # false: connect to ammeters that are already running
  ready_timeout_seconds: 10

ammeters:
  greenlee:
    port: 5000
    command: "MEASURE_GREENLEE -get_measurement"
    method: "Ohm's law"
    type: greenlee               # kind of ammeter, and which emulator to start; defaults to the name above
    host: localhost              # where the ammeter listens; defaults to localhost
  entes:
    port: 5001
    command: "MEASURE_ENTES -get_data"
    method: "Hall effect"
  circutor:
    port: 5002
    command: "MEASURE_CIRCUTOR -get_measurement"
    method: "Rogowski coil integration"
    # sampling:                  # optional override for this ammeter only
    #   measurements_count: 20

analysis:
  statistical_metrics: [mean, median, std_dev, min, max]
  reliability:
    bootstrap_resamples: 2000
    confidence_level: 0.95
    seed: 12345
  visualization:
    enabled: true
    plot_types: [time_series, histogram, comparison_boxplot, robust_cv, timing]

result_management:
  results_dir: results

logging:
  level: INFO
```

This keeps every section and key of the supplied file, fills in the empty ones, and adds new keys only where the design needs them.

Each key under `ammeters:` is the ammeter's name, used in run IDs and reports, and passed to `run_test(ammeter_type)` (the supplied parameter name is kept). A name may contain only letters, digits, `_` and `-`, because it becomes part of a run ID and of a directory name; any other name is a configuration error. This keeps run IDs valid file names on every system (D4), and stops a name such as `../x` from writing outside `results/runs/`. `type` says what kind of ammeter it is, which is the type recorded in each run (RES-2) and the emulator the launcher starts; it defaults to the name. Keeping the two apart lets the configuration hold two ammeters of the same kind, for example `greenlee` and `greenlee_bench2` on different ports, without code changes (BON-8). `method` defaults to the method of the type (Ohm's law for `greenlee`, Hall effect for `entes`, Rogowski coil integration for `circutor`); an ammeter of another type must give it, because the comparison report names it (BON-5). `host` defaults to `localhost`. The supplied emulators always listen on `localhost`, so when the framework starts them, any other host is a configuration error; with real ammeters, each can be on its own host. Unknown values in `statistical_metrics` or `plot_types` are configuration errors. An unknown `type` is an error only when the framework is to start the emulators (`emulators.start: true`), because only then does it need an emulator class; with real ammeters, `type` is free text.

`logging.level` must be one of `DEBUG`, `INFO`, `WARNING`, `ERROR` and `CRITICAL`.

`statistical_metrics` chooses which statistics the reports show, except the mean, which they always show (section 3.9). All of them, and the consistency figures, are always computed and saved, so that every `run.json` has the same structure (API-2) and any two runs can be compared.

`confidence_level` defaults to 0.95, the level section 9.1 of the specification sets as the default. Another value is accepted, and the comparison report then states the level it used.

Logs always go to `results/logs/` under the current directory, where the supplied logger writes them, even if `results_dir` is changed. When the framework is started from the repository root, as the README instructs, this is the same `results/` folder as the runs.

`command` is sent exactly as written, including any spaces or line break at its end, because some instruments need a line break to end a command (`"MEASURE?\n"`). The emulators compare the whole command, so a stray space gets no reply. Reports show a line break as `\n`. Text with a character that UTF-8 cannot write is a configuration error.

`config.yaml` contains only ASCII characters. The supplied `load_config()` opens it in the system's default encoding, which on Windows is not UTF-8, and it stays unchanged (specification, Q12).

## 6. Changes to the supplied code

Following Q10, existing logic in the supplied code changes only to fix a bug; new code is added where it belongs. Each change below fixes an issue listed in section 8 of the specification, carries out a decision in section 9, or adds code without changing what is there. The final documentation will explain each one (CON-1).

| File | Change | Reason |
|---|---|---|
| `main.py` | Read ports and commands from `config.yaml`, with 5000 to 5002 and the documented commands as defaults; pass each port to its `run_*_emulator` function; add `--config`; check the ports are free; uncomment the requests; print the returned values; exit with code 1 if a request fails and 2 if the configuration cannot be used or a port is in use (Q13); replace `time.sleep(5)` with `wait_until_ready`; write output as UTF-8 | SETUP-1 fails without it; ports configurable (Q1, Q7, D11); the Greenlee emulator crashes on Windows when output is piped (CON-3) |
| `Ammeters/Circutor_Ammeter.py` | Remove the extra `-current` from the command | the documented command gets no reply (Q2) |
| `Ammeters/base_ammeter.py` | Set `SO_REUSEADDR` before `bind`, except on Windows, with a comment | emulators cannot restart (Q7) |
| `src/testing/test_framework.py` | Import `Dict`; implement `run_test()`, keeping its signature; add `run_all()`, `compare()` and `close()`; in the constructor, resolve a relative path from the repository root, build the validated settings, and accept optional sampling values and a fault to simulate from the command line | the module cannot be imported, and `run_test()` is empty (API-1); ERR-1 and BON-8 (sections 3.1 and 3.5) |
| `src/utils/logger.py` | Add handlers and a level in `_setup_logger`; add `close()` | no log is ever written; without `close()`, a later test would write to the first one's file |
| `Ammeters/client.py` | `request_current_from_ammeter` returns the value, reads until the connection closes, takes a timeout and raises typed errors; it no longer prints; connections try IPv4 addresses first | bug in section 8 of the specification; API-1, ERR-1 (D11); without IPv4 first, requests to `localhost` could time out on Windows (section 3.2, CON-3) |
| `src/utils/config.py` | Add `load_settings()` and the settings classes; `load_config()` unchanged | ERR-1, SAMP-1 to SAMP-3, BON-8 |
| `requirements.txt` | Add `pytest>=7.0`, in the same style as the supplied entries; supplied entries unchanged | D10, Q11 |
| `config/config.yaml` | Fill in the empty settings and uncomment the ammeters, keeping the supplied keys (section 5) | SAMP-1 to SAMP-3 and Q6 |
| `README.md` | Correct the file names; add usage; explain the port 5000 conflict on macOS and how to avoid it; explain the difference between `src/testing/` and `tests/`; say that `config.yaml` must contain only ASCII characters | DEL-2, Q7, Q12 |
| `.gitignore` | Add `/results/`, anchored to the repository root so that the `src/results/` package is not ignored | D7 |
| Supplied Python files except `examples/run_tests.py` | Add English comments where the purpose is not obvious. Existing comments, including the Hebrew ones, stay as they are. | CON-5 |

Logic left unchanged, though comments may be added where the purpose is not obvious (CON-5): `src/utils/Utils.py` and the emulator measurement code. Left entirely unchanged: `examples/run_tests.py` (Q8).

## 7. Dependencies (CON-2, SETUP-2)

The supplied entries in `requirements.txt` stay (Q11), and every library in it is used, so none is installed for nothing:

| Library | Used for |
|---|---|
| PyYAML | reading `config.yaml` |
| numpy | the ANL-1 statistics; seeded random generator for the bootstrap |
| scipy | `median_abs_deviation` and `bootstrap` (BON-2, BON-4, BON-6) |
| pandas | readings CSV, the run list, the comparison table |
| matplotlib | drawing and saving every plot (BON-1) |
| seaborn | histogram and box plots (BON-1) |
| pytest | running the tests in `tests/` (added) |

**D10. pytest for the tests.** The one addition is pytest, added to `requirements.txt` (Q11). None of the supplied libraries is a test runner.

The functions named above exist in the minimum versions the supplied file allows (scipy 1.7 added `bootstrap`; seaborn 0.11 added `histplot`). One version issue will be handled in the code and noted in the documentation, without changing the supplied entries: scipy 1.15 introduced an `rng` argument for `bootstrap` in place of `random_state`, so the code passes the seed in a way that works with both old and new versions.

All libraries actually installed, with their versions, will be listed in the final documentation, as SETUP-2 asks.

**D13. Python 3.11 or later.** Python 3.9 and 3.10 no longer receive security fixes. Python 3.11 is also the first version whose `time.sleep` is precise to about a millisecond on Windows; before it, sleeps on Windows were rounded to about 15 ms, which would make sampling above roughly 60 Hz unreliable there (CON-3, SAMP-4). Paths are built with `pathlib`, files are written as UTF-8 with explicit newline handling, and no code depends on the operating system except the `SO_REUSEADDR` line (CON-3).

**Platforms.** Linux, macOS and Windows are supported (Q7). The design needs nothing special for macOS: `SO_REUSEADDR` applies there as on Linux, `multiprocessing` starts child processes there the same way as on Windows, and `time.sleep` is precise. Two points are documented in the README:

- **Port 5000.** macOS's AirPlay Receiver often uses it. The README explains the error the user then sees, and the two ways round it: change the ports in `config.yaml` (or pass another file with `--config`), or turn off AirPlay Receiver in System Settings.
- **Python.** macOS does not include Python 3.11, and the command is usually `python3`. The README says how to install it.

**D12. Continuous integration.** A GitHub Actions workflow, `.github/workflows/tests.yml`, runs the whole test suite on GitHub's Linux, macOS and Windows machines whenever a pull request to `main` is opened or updated, and on every push to `main`:

- Operating systems: `ubuntu-latest`, `macos-latest` and `windows-latest`. Python: 3.11, the minimum supported version, and the newest stable version, so that both ends of the supported range are tested.
- Steps: check out the code, set up Python, `pip install -r requirements.txt`, run `pytest`, run the real-time timing test (T-SAMP-5) again with its output shown, so that its figures can be read in the log, then run `python main.py` as a user would (SETUP-1). On Linux and Windows that last step uses the default ports. On macOS it passes `--config` with a copy of `config.yaml` whose ports are 5100 to 5102, written by that step of the workflow, so that it does not depend on whether port 5000 is free there; no extra file is added to the repository. The pytest suite needs no such change, because its tests always use free ports. If the tests fail, the plots and logs they wrote are uploaded with the result, to help find the cause; `--basetemp` makes pytest keep its temporary folders in the workspace for this.
- The workflow can only read the repository (`permissions: contents: read`) and uses no secrets.
- Shared machines are slower and less steady than a desktop. The real-time timing test (T-SAMP-5) therefore allows a larger error in the run's total time when it detects it is running in CI, and the report of the run says so; its lateness limit is the same as on a desktop, because GitHub's Linux and Windows machines keep well within it. On GitHub's macOS machines, which are virtual and whose sleeps wake tens of milliseconds late, it does not limit lateness at all; it still checks the run length, which shows that timing error does not build up.

The workflow is the evidence for CON-3: the result shows on each pull request as passed or failed, for each operating system.

New code follows CON-5 as well: a comment wherever the purpose or reason is not obvious, and a docstring on each public class and function.

## 8. Extending the framework

| To add | Change |
|---|---|
| An ammeter with the same TCP protocol | a block under `ammeters:` in `config.yaml`. Only a new *kind* of emulator also needs one line in `EMULATOR_CLASSES` |
| An ammeter with another protocol (serial, HTTP) | a class with a `read()` method, and the line in `AmmeterTestFramework` that creates the ammeter; settings other than host, port and command also need reading in `src/utils/config.py` |
| A statistic | a field in `Statistics` and its calculation in `analyse()`, in `src/analysis/statistics.py`; and its name in `STATISTICAL_METRICS` in `src/utils/config.py`, so that `statistical_metrics` accepts it; and its label in `src/reporting/text.py`, so that the reports show it; and an entry in `RUN_FORMAT` in `src/results/models.py`, with a higher `SCHEMA_VERSION` |
| A plot | a function in `src/reporting/plots.py`, listed there in `RUN_PLOTS` or `COMPARISON_PLOTS`; and its name in `PLOT_TYPES` in `src/utils/config.py`, so that `plot_types` accepts it |
| A fault | a mode in `FaultyEmulator` and its name in `FAULT_MODES`, both in `src/simulation/faults.py`; `--simulate-fault` then accepts it |

## 9. Design decisions

Summary of the decisions above, for the design documentation (DEL-4). The exam asks for *brief* documentation of the design decisions, so the examiner summary's design section is short: one line per decision (D1 to D13), with a link to this document for the details.

| # | Decision | Alternatives considered | Reason |
|---|---|---|---|
| D1 | The framework runs the emulators in a child process | threads in the same process | keeps emulator output out of reports; reaches the ammeter only over TCP, like real hardware |
| D2 | Sample on an absolute schedule; never skip late samples | sleep a fixed interval after each sample | timing error does not build up (SAMP-4); the count is always met |
| D3 | Test ammeters one after another | in parallel | simpler, more trustworthy timing |
| D4 | Run ID = UTC time, ammeter name, random hex | counter, UUID | unique without a shared counter; sortable and readable |
| D5 | Write to a temporary directory, then rename | write files in place | a failed save cannot damage results (RES-1) |
| D6 | JSON and CSV files | SQLite | readable without tools; enough for the expected volume |
| D7 | `results/` ignored by Git; samples copied to `docs/sample-results/` | commit `results/` | keeps the repository clean and avoids publishing every local run |
| D8 | Use the supplied libraries: numpy and scipy for analysis, pandas for tables, matplotlib and seaborn for plots | the Python standard library only, and remove the rest | the supplied code chose them (Q11); established, tested implementations are less likely to be wrong than hand-written ones |
| D9 | Record a failed reading and continue; stop after several failures in a row | stop at the first failure; never stop | one dropped reply does not lose a long run, but a dead ammeter stops it quickly |
| D10 | pytest for the tests, added to `requirements.txt` | the standard library's `unittest` | shorter tests and clearer failure messages; none of the supplied libraries is a test runner |
| D11 | Fix `request_current_from_ammeter` to return the value, time out and raise clear errors; `main.py` prints | add a second client function and leave the supplied one as it is | the supplied function cannot do its job for the framework, so it is a bug (Q10); one client is simpler than two |
| D12 | GitHub Actions runs the tests on Linux, macOS and Windows for each pull request | test on Linux only | the only direct evidence that the code works on macOS and Windows (CON-3) |
| D13 | Python 3.11 or later | Python 3.9 or later | older versions no longer get security fixes; 3.11 is the first with precise sleeps on Windows (SAMP-4) |

## 10. Questions and answers

The questions raised while writing the specification are recorded, with their answers and reasons, in [section 9 of the specification](../specs/ammeter-test-specification.md#9-decisions). The decisions made in this design are summarised in section 9 above. No questions are open.
