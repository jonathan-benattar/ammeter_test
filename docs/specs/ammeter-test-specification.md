# Ammeter Testing Framework: Specification

**Status:** Approved on 2026-12-17

**Source:** [Exam/ammeter-test-specification.md](../../Exam/ammeter-test-specification.md) and [its PDF version](../../Exam/ammeter-test-specification.pdf). The two contain the same requirements. If this document and the source disagree, the source wins.

## 1. Objective

Design a comprehensive testing framework for current measurement systems using multiple ammeter types, demonstrating software testing skills in an embedded systems context.

## 2. System overview

The framework runs on the analysis computer and exchanges data with the selected ammeter. In this project the ammeters are software emulators, so no hardware is needed.

```mermaid
flowchart TB
    PS["Power Supply<br>0-12V DC"] -->|Power| EB
    PS -->|Power| AM
    subgraph EB["Embedded Board"]
        MCU["Microcontroller"]
        MEM["Memory Space"]
        COM["Communication Interface"]
    end
    EB -->|Measurement| AM["Selected Ammeter<br>(the emulators)"]
    AM <-->|Data Transfer| PC["Analysis Computer<br>(our code runs here)"]
```

## 3. Core requirements

"Source" gives the matching heading in the exam document. "Done when" is our own acceptance check, not exam text.

| ID | Requirement | Source | Done when |
|---|---|---|---|
| SETUP-1 | Make the `main.py` script work and return data from the ammeters. | Before You Start | `python main.py` prints a measurement from each of the three ammeters. |
| SETUP-2 | Write which libraries were installed in the final documentation. | Before You Start | The documentation lists every library that was installed. |
| API-1 | Develop a unified testing interface that works with multiple ammeter types (Greenlee, ENTES, CIRCUTOR). | 1. Unified Measurement API | The same call tests any of the three types. |
| API-2 | Provide consistent result reporting. | 1. Unified Measurement API | Results have the same structure for every type. |
| SAMP-1 | Make the number of measurements configurable. | 2. Measurement Sampling | The setting controls how many samples are taken. |
| SAMP-2 | Make the total test duration configurable. | 2. Measurement Sampling | The setting controls how long the test runs. |
| SAMP-3 | Make the sampling frequency configurable. | 2. Measurement Sampling | The setting controls the interval between samples. |
| SAMP-4 | Ensure precise timing and data collection. | 2. Measurement Sampling | Each sample has a timestamp, and timing error does not build up over a run. |
| ANL-1 | Implement comprehensive result analysis, including mean, median, standard deviation, minimum and maximum current. | 3. Result Analysis | All five values are correct for a known data set. |
| RES-1 | Create a robust result archiving system that gives each test run a unique identification. | 4. Result Management | No two runs share an ID, and a failed save never damages earlier results. |
| RES-2 | Store metadata with each run. | 4. Result Management | A saved run records at least its ammeter type, time and sampling settings. |
| RES-3 | Allow easy retrieval and comparison of historical results. | 4. Result Management | A saved run can be loaded by its ID and compared with another. |
| ERR-1 | Handle errors comprehensively. | Evaluation Criteria, item 3 | An unreachable ammeter, an empty or invalid reply, a timeout and an invalid configuration each give a clear error. |

## 4. Bonus requirements

| ID | Requirement | Source | Done when |
|---|---|---|---|
| BON-1 | Visualize measurement data, including advanced visualization techniques. | 3. Result Analysis; Bonus Challenges | A run can produce plots of its readings over time and their distribution, and a comparison plot across ammeters. |
| BON-2 | Evaluate performance consistency. | 3. Result Analysis | Each run reports the consistency figures in section 9.1. |
| BON-3 | Compare measurements across different ammeter types. | 5. Accuracy Assessment | One report shows all three types side by side. |
| BON-4 | Determine relative accuracy. | 5. Accuracy Assessment | The report gives relative precision and states the accuracy limit in section 9.1. |
| BON-5 | Identify the most reliable measurement method. | 5. Accuracy Assessment | The report names the top-ranked ammeter and its measurement method, or says there is no clear winner. |
| BON-6 | Use statistical techniques to quantify measurement precision. | 5. Accuracy Assessment | The statistics in section 9.1 are correct for a known data set. |
| BON-7 | Implement error simulation. | Bonus Challenges | Tests can trigger the ammeter and reply errors listed in ERR-1 on demand. |
| BON-8 | Create a configuration-driven testing approach. | Bonus Challenges | Ammeters, sampling and outputs can be changed in `config.yaml` without changing code. |

## 5. Technical constraints

| ID | Constraint |
|---|---|
| CON-1 | Use the existing ammeter emulation infrastructure. If its code has an error, fix it and explain the fix in the documentation. |
| CON-2 | Minimize external library dependencies. |
| CON-3 | Ensure cross-platform compatibility. |
| CON-4 | Provide clear, readable code. |
| CON-5 | Add inline comments wherever the code's purpose or reasoning is not obvious. This covers new code and the supplied code, except `examples/run_tests.py` (Q8). *Our addition.* |

## 6. Deliverables

| ID | Deliverable |
|---|---|
| DEL-1 | Complete Python implementation |
| DEL-2 | README with usage instructions |
| DEL-3 | Sample test results |
| DEL-4 | Brief documentation explaining design decisions |
| DEL-5 | A summary document for the examiner. *Our addition.* |

DEL-5 must sum up everything that was done and contain all the documentation the exam requires, so that the examiner can read it on its own:

- What was built, and the status of each requirement, including the bonus items
- Usage instructions (DEL-2)
- The libraries that were installed (SETUP-2)
- Each error found in the supplied code, its cause and its fix (CON-1)
- The design decisions and the reasons for them (DEL-4)
- Sample test results and what they show (DEL-3)
- Known limits, including the accuracy limit in section 9.1

The README is still delivered separately, because DEL-2 asks for it.

## 7. Evaluation criteria

The submission will be assessed on:

1. Code quality and structure
2. Flexibility of the testing framework
3. Comprehensive error handling
4. Clear and informative result reporting
5. Potential for extension and reuse

## 8. Known issues in the supplied code

Found by reading the code and running a temporary copy. None has been fixed yet.

| Issue | Location | Affects |
|---|---|---|
| The measurement requests are commented out, and their commands lack the arguments the emulators expect. | `main.py` | SETUP-1 |
| The ports in `main.py` (5001-5003) differ from those in the README and config (5000-5002). | `main.py` | SETUP-1 |
| The CIRCUTOR emulator expects an extra `-current` that the README and config do not include. Sending the documented command returns no data. | `Ammeters/Circutor_Ammeter.py` | SETUP-1 |
| An emulator cannot restart on the same port soon after serving a request. It fails with `Address already in use`. The planned fix is in Q7. | `Ammeters/base_ammeter.py` | SETUP-1 |
| `Dict` is used without being imported, so importing the module fails. | `src/testing/test_framework.py` | API-1 |
| `run_test()` is empty. | `src/testing/test_framework.py` | API-1 |
| The example calls `run_test()` without the required ammeter type. | `examples/run_tests.py` | Nothing; will not be fixed (Q8) |
| The example cannot be run as `python examples/run_tests.py`, because Python does not find `src`. The README says not to use this example. | `examples/run_tests.py` | Nothing; will not be fixed (Q8) |
| The logger has no handler or level, so it never writes a log file. | `src/utils/logger.py` | Error reporting |
| The sampling settings are empty and the ammeter settings are commented out. | `config/config.yaml` | SAMP-1 to SAMP-3, BON-8 |
| The README names files that do not exist: `AmmeterTester.py`, `run_test.py` and `Ammeters/main.py`. | `README.md` | DEL-2 |

## 9. Decisions

The exam does not answer these questions.

| # | Question | Status | Decision |
|---|---|---|---|
| Q1 | Which ports are correct? | Decided | 5000 (Greenlee), 5001 (ENTES) and 5002 (CIRCUTOR), as in the README and config. `main.py` will be changed to match. Ports stay configurable, because macOS often already uses port 5000 (CON-3). |
| Q2 | Which CIRCUTOR command is correct? | Decided | `MEASURE_CIRCUTOR -get_measurement`, as in the README and config. The extra `-current` in the emulator is treated as a bug: remove it from `Ammeters/Circutor_Ammeter.py` and explain the fix in the documentation (CON-1). |
| Q3 | What if count, duration and frequency conflict? | Decided | Accept any two and calculate the third. If all three are set and disagree, reject the configuration with a clear error. |
| Q4 | How is reliability compared? | Decided | By relative precision, using the method in section 9.1. |
| Q5 | Which bonus requirements are in scope? | Decided | All of them, after the core requirements are finished. |
| Q6 | What if fewer than two of count, duration and frequency are set? | Decided | Reject the configuration with a clear error. The supplied `config.yaml` sets none, so we will add working values. |
| Q7 | How should the emulator restart problem be handled? | Decided | During implementation, set `SO_REUSEADDR` before `bind` in `Ammeters/base_ammeter.py`, with a comment explaining the line. Apply it on Linux and macOS only, because on Windows it can let two running programs share a port. Replace the fixed 5-second sleep in `main.py` with a wait that ends when every emulator is ready. It must work on Linux and Windows (CON-3), and the documentation must explain the fix (CON-1). |
| Q8 | Should `examples/run_tests.py` be fixed? | Decided | No. Leave it unchanged, because the README says not to use it. |

### 9.1 Reliability comparison method

Applies to BON-2 to BON-6.

| Statistic | Formula | Use | Basis |
|---|---|---|---|
| Robust coefficient of variation | 1.4826 × MAD / median | **Ranks the ammeters; lowest is most reliable** | NIST handbook advice to use MAD for long-tailed data |
| Coefficient of variation (CV) | s / mean | Reported for reference | Common practice |
| Standard uncertainty of the mean | s / √n | Reported with each mean | GUM (JCGM 100:2008), Type A evaluation |

Here s is the sample standard deviation, n is the number of samples, and MAD is the median absolute deviation from the median.

- **What is ranked:** each ammeter uses one measurement method, so ranking the ammeters also ranks the methods: Ohm's law (Greenlee), Hall effect (ENTES) and Rogowski coil integration (CIRCUTOR).
- **Why relative values:** the ammeters work at very different scales, from about 0.03 A to 70 A, so their standard deviations cannot be compared directly.
- **Why a robust value for ranking:** Greenlee divides by a random resistance, which sometimes produces very large readings. A few of these can dominate the standard deviation, and so the CV.
- **Uncertain rankings:** calculate a 95% bootstrap confidence interval for each robust CV. If the intervals of the top two overlap, report that there is no clear winner.
- **Accuracy limit:** ISO 5725 separates trueness (closeness to the true value) from precision (closeness of repeated results). The emulators provide no true value, so only precision can be assessed. Reports must say so.
- **Emulator limit:** each reading is a new random value, not a repeat measurement of one fixed current. The ranking therefore describes the emulators, not the real products.

References: [GUM, section 4](https://www.iso.org/sites/JCGM/GUM/JCGM100/C045315e-html/C045315e_FILES/MAIN_C045315e/04_e.html), [ISO 5725-1:2023](https://www.iso.org/standard/69418.html), [NIST handbook, measures of scale](https://itl.nist.gov/div898/handbook/eda/section3/eda356.htm).

## 10. Wording changes from the exam document

No requirement was removed or weakened. Three were added: ERR-1, taken from the exam's evaluation criteria, and CON-5 and DEL-5, which are our own.

| Change | Reason |
|---|---|
| Added an ID to each requirement. | So that design, code and tests can refer to it. |
| Split grouped bullets into separate requirements and turned fragments into sentences. | So that each can be tested on its own. |
| Added "Done when" checks. | Phrases such as "easy retrieval" and "precise timing" cannot be tested as written. |
| Moved all bonus items into one section and merged the two visualization items. | The exam lists them in three places, with visualization in two. |
| Left out the background introduction and the instructions to read the documents. | They contain no requirements. |
| Redrew the diagram with the board's components inside the board. | The original shows the Embedded Board twice, with one copy unconnected. |
| Added sections 8 and 9. | They record findings and decisions that the exam leaves to us. |
