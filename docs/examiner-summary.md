# Ammeter Testing Framework: Summary for the Examiner

This document sums up the whole submission and can be read on its own. The details are in the [specification](specs/ammeter-test-specification.md), the [design](design/ammeter-test-design.md) and the [test plan](design/test-plan.md). A slide version is in [presentation/ammeter-test-framework.pptx](presentation/ammeter-test-framework.pptx).

## 1. What was built

A Python framework that tests the three supplied ammeter emulators, Greenlee, ENTES and CIRCUTOR, through one interface:

- **One call tests any ammeter:** `framework.run_test("entes")`, or `python -m src run` from the command line. Every run returns and saves the same structure.
- **Timed sampling:** any two of sample count, duration and frequency; samples follow an absolute schedule, so timing error does not build up.
- **Analysis:** mean (with its standard uncertainty), median, standard deviation, minimum, maximum, and consistency figures.
- **Result archive:** every run gets a unique ID and is saved with its metadata, readings, report and plots; saved runs can be listed, loaded and compared.
- **Ranking:** the ammeters are ranked by precision, with bootstrap confidence intervals; a winner is named only when the data supports it.
- **Error handling and fault simulation:** every failure has its own exception and a clear message; a fault-injecting emulator triggers each one on demand.
- **Configuration-driven:** ammeters, sampling, analysis, plots and outputs are set in `config/config.yaml`.

In figures: about 3,300 lines of application code (including the supplied code) and 3,100 lines of tests; 239 test functions, which run as 428 test cases; GitHub Actions runs them on Linux, macOS and Windows, with Python 3.11 and the newest Python, for every pull request.

## 2. Status of the requirements

The requirement IDs are those of the [specification](specs/ammeter-test-specification.md). Every core and bonus requirement is met.

| ID | Requirement | Status | Where |
|---|---|---|---|
| SETUP-1 | `main.py` works and returns data | Done | `main.py`; fixes in section 5 |
| SETUP-2 | List the libraries installed | Done | section 4 |
| API-1 | Unified testing interface | Done | `run_test()` in `src/testing/test_framework.py`; `Ammeter` interface in `src/testing/ammeter.py` |
| API-2 | Consistent result reporting | Done | same dictionary, files and report sections for every ammeter |
| SAMP-1 to SAMP-3 | Configurable count, duration and frequency | Done | `config.yaml` or `--count`, `--duration`, `--frequency`; any two |
| SAMP-4 | Precise timing | Done | absolute schedule; lateness of every sample recorded; under 0.2 ms on a desktop |
| ANL-1 | Mean, median, standard deviation, minimum, maximum | Done | `src/analysis/statistics.py` |
| RES-1 | Unique run IDs; safe archiving | Done | ID = UTC time, ammeter, random part; saved to a temporary folder, then renamed |
| RES-2 | Metadata with each run | Done | `run.json`: ammeter, times, sampling settings, environment, timing, errors |
| RES-3 | Retrieval and comparison of past runs | Done | `list`, `show`, `compare RUN_ID ...` |
| ERR-1 | Comprehensive error handling | Done | section 6 |
| BON-1 | Visualization | Done | five plot types (section 7) |
| BON-2 | Performance consistency | Done | robust CV, CV, standard uncertainty, timing figures in every report |
| BON-3 | Compare ammeter types | Done | one comparison report, all ammeters side by side |
| BON-4 | Relative accuracy | Done | relative precision with intervals; the accuracy limit is stated (section 9) |
| BON-5 | Most reliable method | Done | the report names the winner and its method, or says there is no clear winner |
| BON-6 | Statistical precision | Done | robust CV, standard uncertainty of the mean, bootstrap confidence intervals |
| BON-7 | Error simulation | Done | `FaultyEmulator` in tests; `--simulate-fault MODE` from the command line |
| BON-8 | Configuration-driven testing | Done | a fourth ammeter, other sampling or other plots need only `config.yaml` |
| CON-1 to CON-5 | Supplied code, few libraries, all platforms, readable code, comments | Met | supplied emulators kept and fixed (section 5); no new runtime library; CI on three systems |
| DEL-1 to DEL-5 | Code, README, sample results, design decisions, this summary | Delivered | this repository |

## 3. How to run it

Python 3.11 or later. From the repository root:

```sh
pip install -r requirements.txt
python main.py                       # start the emulators, print one reading from each
python -m src run                    # test every ammeter and save the runs
python -m src compare                # test every ammeter and rank them
python -m src compare RUN_ID ...     # rank saved runs
python -m src run --simulate-fault intermittent   # show the error handling
python -m src list                   # list saved runs
python -m src show RUN_ID            # show a saved run's report
pytest                               # run the tests
```

The [README](../README.md) covers every option, the configuration, the results folder, using the framework from Python, and troubleshooting (including port 5000 on macOS).

## 4. Libraries (SETUP-2)

No library was added for the framework itself: the supplied `requirements.txt` already listed what it needs, and every entry is used. pytest was added for the tests.

| Library | Used for | Version tested |
|---|---|---|
| PyYAML | reading `config.yaml` | 6.0.5 |
| numpy | statistics; seeded random generator for the bootstrap | 2.4.6 |
| scipy | median absolute deviation and bootstrap | 1.17.1 |
| pandas | readings CSV, run list, comparison table | 3.1.2 |
| matplotlib | drawing and saving plots | 3.11.2 |
| seaborn | histogram and box plot | 0.13.2 |
| pytest | the tests (added) | 9.2.0 |

CI installs the newest versions allowed by `requirements.txt`, on Python 3.11 and the newest Python.

## 5. Errors found in the supplied code, and their fixes (CON-1)

Each was found by reading the code and running a copy, before anything was changed. The supplied logic was changed only to fix a bug.

| Problem | Cause | Fix |
|---|---|---|
| `main.py` printed nothing | The measurement requests were commented out, and their commands lacked the arguments the emulators expect | Requests restored with the documented commands; `main.py` prints each reading and exits with a meaningful code |
| `main.py` used the wrong ports | It used 5001 to 5003; the README and config use 5000 to 5002 | Ports and commands are read from `config.yaml`, with 5000 to 5002 as defaults |
| CIRCUTOR never answered | The emulator expected `MEASURE_CIRCUTOR -get_measurement -current`, but the README and config send the command without `-current` | `-current` removed from `Ammeters/Circutor_Ammeter.py` |
| An emulator could not restart soon after use (`Address already in use`) | The port stays reserved for a while after a connection closes | `SO_REUSEADDR` set before `bind` in `Ammeters/base_ammeter.py`, except on Windows, where it would let two programs share a port. The fixed 5-second wait in `main.py` was replaced by a wait that ends as soon as every emulator accepts connections |
| Importing the framework failed | `Dict` was used in `src/testing/test_framework.py` without being imported | Import added |
| `run_test()` did nothing | It was empty | Implemented, with the same signature |
| The client could not be used by a program | `request_current_from_ammeter` printed the reply instead of returning it, had no timeout, and did not report errors | It returns the reading, times out, and raises a specific error for each failure; it no longer prints |
| No log was ever written | The logger built a file name but attached no handler and set no level | File handler (UTF-8), console handler for warnings, and a level added |
| The configuration could not be used | The sampling settings were empty and the ammeters were commented out | Working values filled in, keeping the supplied keys |
| The Greenlee emulator stopped on Windows when output was piped | It prints `Ω`, which Windows' default encoding for pipes (cp1252) cannot write; the error stopped its server thread | `main.py` and the framework's emulator process write their output as UTF-8; the emulator is unchanged |
| The README named files that do not exist | Out of date | Rewritten |

`examples/run_tests.py` also has errors, but the README says not to use it, so it was left unchanged.

## 6. Error handling (ERR-1)

All errors derive from `AmmeterTestError` in `src/errors.py`, so a caller can catch them all or each one separately: `ConfigError`, `AmmeterUnreachableError`, `AmmeterTimeoutError`, `EmptyReplyError`, `InvalidReplyError` and `ResultStoreError`. Every message names the ammeter, port or file involved, for example `greenlee (localhost:5000): no reply within 1.0 s`.

- An invalid configuration lists every problem at once, and nothing runs.
- A failed reading is recorded and the run continues; three failures in a row stop it, and what was measured is still saved.
- A failed save leaves earlier results untouched; a damaged saved run is reported by name and skipped when listing.
- If a report or plot cannot be made, the run is still saved, with a warning.
- Exit codes: 0 success, 1 failed readings or another runtime error, 2 invalid input.

`--simulate-fault` triggers each fault from the command line: no reply, text that is not a number, `nan`, a late reply, or a random mix.

## 7. Design decisions (DEL-4)

One line per decision; the [design](design/ammeter-test-design.md#9-design-decisions) gives the alternatives and details.

| # | Decision | Reason |
|---|---|---|
| D1 | The framework runs the emulators in a child process | keeps their output out of reports; the framework reaches them only over TCP, as with real hardware |
| D2 | Sample on an absolute schedule; never skip late samples | timing error does not build up, and the count is always met |
| D3 | Test ammeters one after another | simpler, more trustworthy timing |
| D4 | Run ID = UTC time, ammeter name and a random part | unique without a shared counter; sorts by time and is readable |
| D5 | Save to a temporary folder, then rename | a failed save cannot damage results |
| D6 | JSON and CSV files, not a database | readable without tools; enough for the expected volume |
| D7 | `results/` not committed; samples copied to `docs/sample-results/` | keeps the repository clean |
| D8 | Use the supplied libraries | established implementations are less likely to be wrong than hand-written ones |
| D9 | Record a failed reading and continue; stop after three in a row | one dropped reply does not lose a long run, but a dead ammeter stops it quickly |
| D10 | pytest for the tests | short tests and clear failure messages |
| D11 | Fix the supplied client instead of adding a second one | it could not do its job, so it was a bug; one client is simpler than two |
| D12 | GitHub Actions on Linux, macOS and Windows | the only direct evidence that the code works on all three |
| D13 | Python 3.11 or later | older versions get no security fixes; 3.11 has precise sleeps on Windows |

**Plots (BON-1):** readings over time, histogram with a density curve, timing (lateness of each sample) for each run, with a logarithmic or cut axis when a few extreme values would hide the rest; for a comparison, a box plot of the readings divided by each ammeter's median (the ammeters differ in scale by a factor of over 2,000) and the robust CV of each ammeter with its confidence interval.

**Extension:** a new ammeter of an existing type needs only an entry in `config.yaml`. A new type, statistic, plot or fault needs one function or class, in the places listed in [section 8 of the design](design/ammeter-test-design.md#8-extending-the-framework).

## 8. How the most reliable ammeter is chosen

The ammeters read from about 0.03 A (CIRCUTOR) to about 70 A (ENTES), so their spreads are compared relative to their size:

| Statistic | Formula | Use |
|---|---|---|
| Robust coefficient of variation | 1.4826 × MAD / \|median\| | ranks the ammeters; lowest is most precise |
| Coefficient of variation | s / \|mean\| | reported for reference |
| Standard uncertainty of the mean | s / √n | shown with every mean |

The robust CV is used for ranking because Greenlee divides by a random resistance as small as 0.1 Ω, which now and then gives a very large reading; a few of these dominate the ordinary CV. MAD is the median absolute deviation, and 1.4826 scales it to match the standard deviation for normal data (NIST handbook).

A bootstrap (2,000 resamples, seeded) gives a 95% confidence interval for each robust CV. The top ammeter is named the winner only if its interval lies wholly below the second one's; otherwise the report says there is no clear winner.

The sample size for the sample results was chosen in advance: a simulation of the emulators' formulas showed that 1,000 readings per ammeter give a clear winner only about half the time, and 3,000 or more almost always. The sample results use 5,000, and were run once.

## 9. Sample results (DEL-3)

Each ammeter was tested once with 5,000 readings at 100 Hz, and the three runs were compared once. The files, plots and a fuller explanation are in [sample-results/](sample-results/README.md).

| Rank | Ammeter | Method | Median | Robust CV | 95% interval | CV |
|---|---|---|---|---|---|---|
| 1 | CIRCUTOR | Rogowski coil integration | 0.0291 A | 0.6255 | 0.6015 to 0.6475 | 0.505 |
| 2 | ENTES | Hall effect | 60.1 A | 0.6982 | 0.6782 to 0.7182 | 0.6059 |
| 3 | Greenlee | Ohm's law | 0.1095 A | 0.8143 | 0.788 to 0.8386 | 4.135 |

- **Verdict: CIRCUTOR is the most reliable.** Its interval does not overlap ENTES's, so the report names it as a clear winner.
- **Greenlee shows why the robust CV is used.** A few readings over 100 times its median give it an ordinary CV of 4.1; the robust CV, 0.81, describes its typical readings.
- **The order matches the emulators' formulas:** CIRCUTOR averages 10 random voltages, ENTES multiplies two random values, Greenlee divides by one. Simulating the formulas gives robust CVs of about 0.61, 0.71 and 0.81, each inside the measured interval.
- **Timing:** over 15,000 readings, mean lateness 0.15 ms, largest 7.8 ms; each run lasted 50.000 s; no reading failed.

## 10. Known limits

- **Precision, not accuracy.** The emulators give no true current, so only precision (how close repeated readings are) can be assessed, not trueness (how close they are to the real value), in the terms of ISO 5725. The reports say so.
- **The emulators are random.** Each reading is a new random value, not a repeated measurement of one fixed current. The ranking describes the emulators, not the real products.
- **Timing on shared machines.** Sampling lateness is under a millisecond on a desktop, but GitHub's virtual macOS machines wake from sleep tens of milliseconds late. The run length stays correct there, so the error does not build up; the timing test does not limit lateness on those machines.
- **One request at a time.** The supplied emulators serve one connection at a time, so ammeters are tested one after another, and very high sampling frequencies are limited by the reply time (about 1 ms locally).
- **matplotlib 3.13** is due to remove an option that seaborn uses for box plots. If it breaks the comparison box plot, the comparison is still saved, and installing `"matplotlib<3.13"` restores the plot.
- **`config.yaml` must be ASCII**, because the supplied `load_config()` reads it in the system's default encoding.

## 11. How the work was done

The work followed a staged process, each stage approved before the next: specification (requirements given IDs, open questions decided and recorded), design, a test plan that maps every requirement to tests, then six implementation milestones, each delivered as its own pull request with its tests and a CI run on all three systems. AI assistance (Claude Code) was used for drafting and implementation under these rules; every change was reviewed line by line before it was committed. The commit history and the closed pull requests show each step.
