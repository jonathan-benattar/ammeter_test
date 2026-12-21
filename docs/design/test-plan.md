# Ammeter Testing Framework: Test Plan

**Status:** Approved on 2026-12-20. On 2026-12-21, during M3: T-RES-5, more cases in T-ANL-2 and T-RES-1 to T-RES-4, and the milestone status column added; `src/__init__.py`, which no milestone covered, assigned to M4. On 2026-12-21, during M4: command-line sampling cases in T-CFG-3, the emulator process in T-ERR-7, and `src/utils/console.py` added, where test logs go (section 1), and cases in T-CFG-1, T-CFG-2, T-SETUP-2, T-RES-2, T-ERR-1, T-ERR-7, T-API-1 and T-API-2 for the problems found in the review updated; the M4 row now says that comparing runs, part of RES-3, comes with M5. On 2026-12-21, during M5: cases in T-CFG-1, T-RES-2, T-RES-4, T-BON-3 and T-BON-5 added, and the number of samples for the sample results (section 5). On 2026-12-21, during M6: cases in T-BON-1 and T-ERR-8 added. On 2026-12-21, during M7: the number of samples for the sample results changed (section 5), the M7 row's code updated, and the T-SAMP-5 limits set from CI figures. On 2026-12-22: cases in T-BON-1 for the logarithmic histogram and the cut timing axis added.

**Based on:** the approved [specification](../specs/ammeter-test-specification.md) and the [design](ammeter-test-design.md). This plan says how each requirement's "Done when" check will be shown to pass. Its tests are written and run milestone by milestone, alongside the code they check (section 7). The Testing stage then runs the whole suite.

## 1. Approach

The tests check this framework, not the ammeters. They live in `tests/`, apart from `src/testing/`, which is the framework itself.

| Level | What it covers | Uses | Speed |
|---|---|---|---|
| Unit | configuration, sampling schedule, statistics, reliability, result store, reports | fake ammeters, a fake clock, temporary directories | well under 1 s each |
| Integration | the client against faulty emulators (T-ERR); a full `run_test` of each ammeter (T-API) | emulators on free ports chosen by the operating system | a few seconds |
| End to end | `python main.py` and `python -m src` as a user runs them (T-SETUP-1, T-BON) | subprocesses, with a temporary config on free ports | a few seconds |

Rules for all tests:

- **No fixed ports.** Tests ask the operating system for free ports and pass them in a temporary configuration, so they do not clash with each other or with other programs.
- **No real waiting where it can be avoided.** The sampler takes its clock and sleep functions as arguments, so schedule tests run instantly with a fake clock. Only one test (T-SAMP-5) checks real timing.
- **Reproducible randomness.** The bootstrap and the faulty emulator take a seed.
- **Each test cleans up.** Results go to a temporary directory, and every emulator a test starts is stopped by the test. Tests that run the framework also run in that directory, so their log files go there too.

The tests run with `pytest` (design, D10). Floating-point results are compared with `numpy.testing.assert_allclose`. Slow and real-timing tests are marked so that they can be skipped with `pytest -m "not slow"`.

Supported platforms are Linux, macOS and Windows (specification, Q7). The tests are run on Linux during development, and on all three by GitHub Actions for each pull request (design, D12).

## 2. Known data set

Used to check ANL-1 and the statistics in section 9.1 of the specification (BON-6). It has one large outlier, like the Greenlee readings, so it also shows why the robust CV is used for ranking.

Data: `[1, 2, 3, 4, 100]`

| Statistic | Expected |
|---|---|
| mean | 22 |
| median | 3 |
| standard deviation (sample, n − 1) | 43.6177 |
| minimum | 1 |
| maximum | 100 |
| MAD | 1 |
| robust CV = 1.4826 × MAD / \|median\| | 0.4942 |
| CV = s / \|mean\| | 1.9826 |
| standard uncertainty of the mean = s / √n | 19.5064 |

The CV is four times the robust CV here, because the single outlier inflates the standard deviation. The tests also cover edge cases: a single value, all values equal, a median of zero, a mean of zero, negative values, values so large that a sum overflows, and an empty list.

## 3. Traceability

Every requirement in the specification, the design section that meets it, and the tests that show it is met.

| Req | Design | Tests | Pass condition |
|---|---|---|---|
| SETUP-1 | 3.3, 6 | T-SETUP-1, T-SETUP-2, plus a manual run of plain `python main.py` | `python main.py` exits with code 0 and prints a number for each of the three ammeters |
| SETUP-2 | 7 | review | the final documentation lists every installed library |
| API-1 | 3.2, 3.5 | T-API-1 | the same `run_test(name)` call succeeds for greenlee, entes and circutor |
| API-2 | 3.6, 3.9 | T-API-2 | the three result dictionaries have identical keys at every level; the three reports have the same headings |
| SAMP-1 | 3.1, 3.4 | T-CFG-1, T-SAMP-1 | the run has exactly the configured number of samples |
| SAMP-2 | 3.1, 3.4 | T-CFG-1, T-SAMP-2 | count and frequency are derived correctly from a configured duration; the run lasts that long |
| SAMP-3 | 3.1, 3.4 | T-CFG-1, T-SAMP-3 | samples are due exactly 1 / frequency apart |
| SAMP-4 | 3.4 | T-SAMP-3, T-SAMP-4, T-SAMP-5 | every sample has a timestamp; a late sample does not shift later due times; real lateness stays within tolerance (except on GitHub's macOS machines, where the run length shows that timing error does not build up) |
| ANL-1 | 3.7 | T-ANL-1 | the five values match section 2 |
| RES-1 | 3.8 | T-RES-1, T-RES-2 | saved runs never share an ID; a save that fails part-way leaves no new directory and earlier runs unchanged |
| RES-2 | 3.6 | T-RES-3 | a saved run contains the ammeter name and type, start and end time, and the resolved sampling settings |
| RES-3 | 3.8 | T-RES-4, T-RES-5 | a run saved and loaded by ID is equal to the original; two stored runs can be compared |
| ERR-1 | 4 | T-CFG-2, T-SAMP-6, T-RES-2, T-RES-5, T-ERR-1 to T-ERR-7 | each situation gives its own error type and a message that names the ammeter, setting or run |
| BON-1 | 3.9 | T-BON-1 | each plot type is written as a non-empty PNG |
| BON-2 | 3.7, 3.9 | T-ANL-2, T-API-2 | the figures are correct, and every run's `run.json` and report contain robust CV, CV, and the mean with its standard uncertainty |
| BON-3 | 3.9 | T-BON-3 | one comparison report lists all three ammeters |
| BON-4 | 3.7, 3.9 | T-BON-3 | the report gives each robust CV with its interval, and states the confidence level and the accuracy limit |
| BON-5 | 3.7 | T-BON-5 | clearly separated data names a winner and its method; overlapping data reports "no clear winner"; runs that cannot be ranked are listed but not ranked |
| BON-6 | 3.7 | T-ANL-2 | the statistics match section 2 |
| BON-7 | 3.10 | T-ERR-1 to T-ERR-5, T-ERR-8 | each fault mode, and an unreachable port, can be set up by a test and gives the expected error |
| BON-8 | 3.1, 5 | T-CFG-3, T-CFG-4, T-BON-8 | an ammeter, the sampling and the outputs change by editing YAML only |
| CON-1 | 6 | review | each fix to the supplied code is explained in the documentation |
| CON-2 | 7 | review | `requirements.txt` keeps its supplied entries (Q11); the only addition is pytest |
| CON-3 | 7 | full test suite and a `main.py` run in GitHub Actions (D12) | the workflow passes on Linux, macOS and Windows |
| CON-4, CON-5 | all | review | in the line-by-line review before delivery |
| DEL-1 to DEL-5 | 3.8 (D7) | review | checked against the list in section 6 of the specification before delivery |

## 4. Test cases

### Configuration

| ID | Case |
|---|---|
| T-CFG-1 | Every pair of count, duration and frequency resolves to the right third value. All three set and agreeing is accepted. Duration × frequency that is not a whole number is rounded down with a warning giving the actual duration (2.5 s at 3 Hz gives 7 samples); 0.3 s at 10 Hz gives 3 samples, not 2. `run` shows the warning; `list`, and `compare` with stored runs, do not. |
| T-CFG-2 | Rejected with `ConfigError`: fewer than two set; all three set and disagreeing; count below 2, including after rounding down; zero, negative, `nan` or text values; an unknown ammeter name passed to `run_test` or `--ammeter`; unknown metric or plot type; port out of range; an ammeter name with characters other than letters, digits, `_` and `-` (for example `greenlee:2` or `../x`); an unknown `logging.level`; `confidence_level` not strictly between 0 and 1; `bootstrap_resamples`, the request timeout, `max_consecutive_failures` or the ready timeout not positive; a host other than `localhost` when the framework starts the emulators; missing file; invalid YAML; text with a character that UTF-8 cannot write. A command keeps the line break at its end. One test checks that a file with several problems reports all of them. |
| T-CFG-3 | A per-ammeter sampling override applies to that ammeter only. Command-line values override the file and are validated the same way; one or more command-line sampling values replace the file's whole sampling block, including any per-ammeter override; an error in one names its option. The default config path, and a relative `results_dir`, are resolved from the repository root when the framework is started from another directory. |
| T-CFG-4 | An unknown `type` is rejected when `emulators.start` is true and accepted when it is false; `method` defaults from the type, and is required for an unknown type. |
| T-SETUP-2 | `main.py`'s settings, checked by calling the function that builds them, without starting emulators: with an empty configuration, ports 5000, 5001 and 5002 and the documented commands; with a configuration that sets only one port, that port and the other defaults; with no configuration file, the defaults and a message; with an invalid port, an empty command, one that is not text or one that UTF-8 cannot write, a section that is not a mapping, two ammeters on one port, invalid YAML or a file that cannot be read, a clear error; extra ammeters in the configuration are ignored. |

### Sampling

All but T-SAMP-5 use a fake clock and a fake ammeter.

| ID | Case |
|---|---|
| T-SAMP-1 | Exactly `count` readings are requested and recorded. |
| T-SAMP-2 | With duration and frequency set, the last sample is due at `duration − 1 / frequency`, and the run ends at `duration`. |
| T-SAMP-3 | Due times are `i / frequency` exactly; each sample records due time, actual time, UTC timestamp and latency. |
| T-SAMP-4 | One reading takes three intervals: the next sample starts at once and is marked late, and the samples after it are back on their original due times. |
| T-SAMP-5 | *Slow, real clock.* 50 samples at 20 Hz from an instant fake ammeter: mean lateness under 5 ms and the run's total time within 50 ms of 2.5 s. In GitHub Actions, whose shared machines are less steady, the run's total time may be up to 100 ms off; the lateness limit is the same, because GitHub's Linux and Windows machines gave a mean lateness of 0.10 to 0.33 ms (figures printed by CI, M7). On GitHub's macOS machines, which are virtual and whose sleeps wake tens of milliseconds late (about 33 ms mean in the first run), lateness is printed but not limited; the run length, and that all samples are taken in order and none early, are still checked. On a real Mac the local limits apply. |
| T-SAMP-6 | A failed reading is recorded and the run continues; `max_consecutive_failures` failures in a row stop it with status `aborted`, and the readings so far are kept. |

### Analysis

| ID | Case |
|---|---|
| T-ANL-1 | Mean, median, standard deviation, minimum and maximum of the known data set. |
| T-ANL-2 | MAD, robust CV, CV and standard uncertainty of the known data set; `null` with a reason for a single value, a median of zero, a mean of zero, a sum that overflows and an empty list. Negative readings give the same positive CVs as positive ones. |
| T-BON-5 | Bootstrap with a fixed seed gives the same interval twice. Three clearly separated data sets name the right winner and its method. Two near-identical data sets report "no clear winner". A run with an undefined robust CV is listed with its reason but not ranked. With fewer than two rankable runs, the report says that no ranking is possible and names no winner. A run whose interval has no finite limits is ranked, but if it is one of the top two there is no clear winner. The interval agrees with one calculated without scipy, does not depend on the other runs, and uses only the good readings. Without a seed, one is chosen and stored, and repeats the result. |

### Result store

| ID | Case |
|---|---|
| T-RES-1 | 1,000 runs of the same ammeter saved within the same second all get distinct IDs *(slow)*. With the random part forced to repeat (patched `secrets.token_hex`), the second save draws a new ID instead of failing or overwriting; an ID that another process is saving is not used either; and if no unused ID can be found, the save fails with an error. The ID gives the start time in UTC. *(Random digits alone do not guarantee uniqueness; see design, D4.)* |
| T-RES-2 | A write that fails part-way (simulated by making the CSV writer raise) raises `ResultStoreError`; so does a results directory that cannot be used. A failed save, or one stopped with Ctrl+C, leaves no run directory and no `.tmp-` directory, and an earlier run still loads unchanged. If only the report fails, the run is saved without it, with a warning. A results directory that cannot be used is found before any reading is taken. The same holds for a comparison: a failed save leaves nothing behind, and a failed report does not lose it. |
| T-RES-3 | A saved `run.json` contains the metadata listed under RES-2, the timing summary, and the reason for each undefined figure. An undefined timing figure is stored as `null`. |
| T-RES-4 | Save, then load by ID: equal to the dictionary `run_test` returned, readings included. `list` filters by ammeter name, by type and by date, and shows the oldest run first. `list` returns a pandas `DataFrame`, and loaded readings come back as a `DataFrame` equal to the saved ones. Comparing two stored runs by ID gives the same result as comparing them in memory. Comparing two runs of the same ammeter works, and runs with different sampling settings produce a note in the report. Fewer than two runs, or the same run twice, is a `ConfigError`. |
| T-RES-5 | Loading an unknown ID, text that is not a run ID (such as `../runs`), or a run whose `run.json` or `readings.csv` is missing, invalid, cut off or holds an impossible value raises `ResultStoreError` naming the ID. Every entry of `run.json` is tried in turn, removed and with values of the wrong kind. `list` skips a damaged run with a warning and still shows the others, and ignores leftover `.tmp-` directories. |

### Errors (ERR-1, BON-7)

T-ERR-1 to T-ERR-4 run the real client against `FaultyEmulator` on a free port; T-ERR-5 runs a whole test through the framework; T-ERR-6 and T-ERR-8 run the command line; T-ERR-7 runs the launcher, the framework and both command lines.

| ID | Case | Expected |
|---|---|---|
| T-ERR-1 | No server on the port; a malformed host name, such as `192.168..5` | `AmmeterUnreachableError` |
| T-ERR-1b | The supplied call style, `request_current_from_ammeter(port, command)` with no timeout given, against a working emulator | returns the reading as a float (the default timeout applies) |
| T-ERR-2 | Fault mode `empty` | `EmptyReplyError` |
| T-ERR-3 | Fault modes `garbage` and `non_finite` | `InvalidReplyError` |
| T-ERR-4 | Fault mode `delay` with a 0.2 s timeout | `AmmeterTimeoutError` within about 0.2 s |
| T-ERR-5 | Fault mode `intermittent` at 30%, fixed seed | run status `completed_with_errors`; error counts by type are correct; statistics use only the good readings |
| T-ERR-6 | Invalid configuration through the command line; and a run with failed readings, from an ammeter whose command in a temporary config gets no reply | exit code 2 and a message naming the setting; exit code 1 for the run with failed readings. These runs set `PYTHONIOENCODING=cp1252`, and the command line must still print its output. A separate check calls the command line's start-up code and confirms that standard output and standard error are then UTF-8 and show a character UTF-8 cannot write as an escape code, because the printed text might contain no character that cp1252 lacks, so the run alone would not show the fix (design, section 3.12) |
| T-ERR-7 | A port is already in use when the framework, or `main.py`, is to start the emulators | `ConfigError` naming the port; through the command line, exit code 2; `main.py` stops with a message naming the port and how to change it, and exits with code 2 (specification, Q13). The framework's emulator process also ends when it is not ready in time, when it hangs, and when the program that started it is killed or ends without closing the framework. If the process ends early, the error comes at once, not after the ready timeout |
| T-ERR-8 | `python -m src run --simulate-fault MODE` for each fault mode; and `--simulate-fault` with `emulators.start: false` | each mode's expected error appears in the run report, and the exit code is 1; the mode is in the output and the logs; `none` gives a normal run and exit code 0; `intermittent` with 50 samples gives every kind of error, and the run finishes; an unknown mode gives exit code 2; with `emulators.start: false`, exit code 2 and a message saying the framework must start the emulators |

Each case also checks the message: the client's errors name the host and port, and errors raised during a run (T-ERR-5) also name the ammeter.

### Integration and end to end

| ID | Case |
|---|---|
| T-SETUP-1 | `python main.py --config <temporary config on free ports>` in a subprocess: exits with code 0 and prints one numeric reading for each ammeter. Run twice in a row on the same ports, to check the restart fix (Q7). One run sets `PYTHONIOENCODING=cp1252`, to check on every system that the Greenlee emulator's `Ω` no longer stops it (design, section 3.3). With one ammeter's command changed in the temporary config, so that it gets no reply, `main.py` prints the error for that ammeter and exits with code 1. With an invalid port in the temporary config, it prints a message naming the setting and exits with code 2 (specification, Q13). |
| T-API-1 | With emulators started by the framework on free ports, `run_test` succeeds for each of the three types and returns a dictionary with status `completed`. `emulators.log` contains Greenlee's lines with `Ω`, which shows the log is written as UTF-8. Each test writes its own log file, in the current directory; an error or Ctrl+C that stops a test is in its log. |
| T-API-2 | The three dictionaries from T-API-1 have the same keys at every level; their reports have the same headings, and each shows the status under its title, the mean with its standard uncertainty, the robust CV and the CV. |
| T-BON-1 | Every plot type is written and is a non-empty PNG. If one plot, every plot or the plotting code itself fails (simulated), the run or comparison is still saved, with a warning, and leaves no partial file or empty folder. With plots turned off, there is no plots folder. Each plot shows the right values: failed readings, the mean and median, lateness, readings divided by their median, and intervals; and it names its run or comparison. Runs without readings, with equal or extreme readings, or with a median of zero still give a plot, which names what it leaves out. The plotting libraries are not loaded unless a plot is drawn. A histogram of positive readings with a long tail has a logarithmic axis that says so, with bars sized for that axis; evenly or normally spread readings, and readings that include zero or a negative value, keep a linear axis. When a few samples are far later than the rest, the timing axis is cut at twice the 99th percentile, the later samples are marked along the top with their number and the largest lateness, and the mean stays in view; it is not cut when no sample stands out, or when almost every sample was on time. |
| T-BON-3 | `python -m src compare` writes one report containing all three ammeters, the ranking with intervals, the confidence level, a verdict, and the accuracy and emulator limits. With `confidence_level: 0.9` in the configuration, the report states 90%. With run IDs, it needs no emulators and gives the same report. If one ammeter does not reply, it is listed but not ranked, and the exit code is 1. One run ID, or a configuration with one ammeter, gives exit code 2 before anything is measured. |
| T-BON-8 | Adding a fourth ammeter in a temporary config (`greenlee_2` with `type: greenlee` on another port) makes `run --ammeter greenlee_2` work with no code change. Changing the sampling block and `plot_types` in the same file changes the run's sample count and the plots written. |

## 5. Sample results (DEL-3)

After the tests pass, the three ammeters are tested with the committed configuration, but with 5,000 samples at 100 Hz (specification, Q16): `python -m src run --count 5000 --frequency 100`. The three runs are then compared with `python -m src compare` and their run IDs. The results are copied to `docs/sample-results/`: the three run directories, and the comparison with its report and plots. The README and the examiner summary link to them and explain what they show. The runs are normal runs, without `--simulate-fault`; `run.json` does not record a simulated fault, so a sample run made with one would have to say so next to it.

## 6. What is not tested

- **Trueness.** The emulators provide no true value, so only precision is assessed (specification, section 9.1).
- **The emulators' measurement formulas.** They are supplied code and random by design. The tests only check that a reply parses as a finite number.
- **`examples/run_tests.py`.** Left unchanged and unused (Q8).

## 7. Milestones

The implementation is delivered in seven milestones. Each one adds its code together with the tests from section 4 that check it, and leaves the repository working: every test written so far passes, on Linux, macOS and Windows. Each milestone is reviewed in Meld and offered to `main` in its own pull request, on its own branch (for example `impl/m1-supplied-code-fixes`).

| # | Milestone | Status | Code | Requirements | Tests |
|---|---|---|---|---|---|
| M1 | Fix the supplied code so `main.py` works | Done ([PR #4](https://github.com/jonathan-benattar/ammeter_test/pull/4)) | `src/errors.py`; `Ammeters/client.py` (D11); `Ammeters/base_ammeter.py` (Q7); `Ammeters/Circutor_Ammeter.py` (Q2); `Ammeters/launcher.py`: `check_ports_free` and `wait_until_ready`; `main.py`; `config/config.yaml`; `src/utils/logger.py`; the `Dict` import in `src/testing/test_framework.py`; `src/simulation/faults.py`; `pytest.ini`; `requirements.txt`; `.gitignore`; `.github/workflows/tests.yml` (D12) | SETUP-1; the client part of ERR-1; BON-7; the CON-1 fixes | T-SETUP-1, T-SETUP-2, T-ERR-1, T-ERR-1b, T-ERR-2 to T-ERR-4, the `main.py` part of T-ERR-7 |
| M2 | Configuration and sampling | Done ([PR #5](https://github.com/jonathan-benattar/ammeter_test/pull/5)) | `load_settings()` and the settings classes in `src/utils/config.py`; `EMULATOR_CLASSES` in `Ammeters/launcher.py`, needed to check `type`; `src/testing/ammeter.py`; `src/testing/sampler.py`; `Sample` in `src/results/models.py`, which the sampler returns; `.gitignore`, anchored so that `src/results/` is not ignored | SAMP-1 to SAMP-4; the configuration part of ERR-1; BON-8 for ammeters and sampling | T-CFG-1, T-CFG-2 (except an unknown ammeter name), T-CFG-3 (except the command line), T-CFG-4, T-SAMP-1 to T-SAMP-6 |
| M3 | Analysis and the result store | Done ([PR #6](https://github.com/jonathan-benattar/ammeter_test/pull/6)) | `src/analysis/statistics.py`; the rest of `src/results/models.py`; `src/results/store.py` | ANL-1; BON-2 (the figures); BON-6; RES-1; RES-2; RES-3 (save, load and list); the result store part of ERR-1 | T-ANL-1, T-ANL-2, T-RES-1 to T-RES-3, T-RES-4 (except comparison, and with a run built in the test instead of one from `run_test`), T-RES-5 |
| M4 | End-to-end framework: all core requirements met, except comparing runs (RES-3, M5) and the documentation (SETUP-2, M7) | Done ([PR #7](https://github.com/jonathan-benattar/ammeter_test/pull/7)) | `run_test()` and `run_all()` in `src/testing/test_framework.py`; `src/reporting/text.py` run reports; `src/__main__.py` with `run`, `list` and `show`; `src/__init__.py`, which makes `src` a regular package; `src/utils/console.py`, the UTF-8 output code moved from `main.py` so that both command lines use it; `EmulatorProcess` in `Ammeters/launcher.py` (D1); command-line sampling values, and commands kept as written, in `src/utils/config.py`; the same check of a command in `main.py`; malformed host names in `Ammeters/client.py`; the report and `check_usable()` in `src/results/store.py`; errors with a traceback kept off the console, and `close()`, in `src/utils/logger.py`; a comment in `src/testing/ammeter.py`; `.github/workflows/tests.yml`, so that the logs of failed tests are uploaded | API-1; API-2; BON-2 (in run reports); the rest of ERR-1 | T-API-1, T-API-2, T-ERR-5, T-ERR-6, the framework part of T-ERR-7, the rest of T-CFG-2 and T-CFG-3, the cases added to T-CFG-1, T-SETUP-2, T-RES-2 and T-ERR-1, the part of T-RES-4 that compares a loaded run with what `run_test` returned |
| M5 | Comparison and reliability | Done ([PR #8](https://github.com/jonathan-benattar/ammeter_test/pull/8)) | `src/analysis/reliability.py`; `robust_cv()` in `src/analysis/statistics.py`, taken out of `analyse()` so that the bootstrap uses the same formula; `Comparison` in `src/results/models.py`; `save_comparison()` in `src/results/store.py`, which shares its code with `save()`; `compare()` in `src/testing/test_framework.py`; the comparison report in `src/reporting/text.py`; `python -m src compare`; descriptions in `src/errors.py` | BON-3; BON-4; BON-5; the comparison part of RES-3 | T-BON-3, T-BON-5, the comparison parts of T-RES-2 and T-RES-4, the case added to T-CFG-1 |
| M6 | Visualization and fault simulation from the command line | Done ([PR #9](https://github.com/jonathan-benattar/ammeter_test/pull/9)) | `src/reporting/plots.py`; plots saved by `src/results/store.py`; `--simulate-fault` in `src/__main__.py`, `simulate_fault` in `src/testing/test_framework.py` and faults in `EmulatorProcess` in `Ammeters/launcher.py`; two functions in `src/reporting/text.py` made public, because the plots use them | BON-1; BON-8 for outputs; BON-7 from the command line | T-BON-1, T-BON-8, T-ERR-8 |
| M7 | Documentation and delivery | Done ([PR #10](https://github.com/jonathan-benattar/ammeter_test/pull/10)) | `README.md`, including a note that matplotlib 3.13 is due to remove an option that seaborn uses for the comparison box plot (`requirements.txt` stays unchanged, Q11); `docs/examiner-summary.md`; `docs/sample-results/` (section 5); `docs/presentation/`, slides for the examiner with screenshots and a chart; a step in `.github/workflows/tests.yml` that prints the T-SAMP-5 timing figures; T-SAMP-5 limits tuned from those figures; the sample run plots redrawn with the plot fix ([PR #11](https://github.com/jonathan-benattar/ammeter_test/pull/11)) | SETUP-2; CON-1 explanations; DEL-1 to DEL-5 | review against section 6 of the specification |

Each milestone depends on the one before it:

- M1 comes first because the fixed client and the launcher are used by everything after it, and because the CI workflow then checks every later pull request on all three systems (CON-3).
- M4 completes the core requirements, except the comparison part of RES-3, which uses the comparison built in M5, and SETUP-2, which is documentation (M7). The bonus milestones M5 and M6 follow it (specification, Q5).
- M5 comes before M6 because two plots, the normalised box plot and the robust CV chart, need a comparison.

Comments (CON-5) are added to each file in the milestone that changes it. `Ammeters/Greenlee_Ammeter.py` and `Ammeters/Entes_Ammeter.py` only gain comments, so they are done in M1.
