# Comparison 20261221T204358Z-compare-add1cd

**Verdict:** circutor is the most reliable (measurement method: Rogowski coil integration). It has the lowest robust CV, and its 95% confidence interval does not overlap that of the next, entes.

## Runs

| Ammeter | Type | Status | Successful readings | Sampling | Run ID |
| --- | --- | --- | --- | --- | --- |
| greenlee | greenlee | completed | 5000 of 5000 | 50 s at 100 Hz | 20261221T204107Z-greenlee-da2c73 |
| entes | entes | completed | 5000 of 5000 | 50 s at 100 Hz | 20261221T204158Z-entes-9a0fe8 |
| circutor | circutor | completed | 5000 of 5000 | 50 s at 100 Hz | 20261221T204249Z-circutor-003973 |

## Measurements

| Ammeter | Mean ± standard uncertainty | Median | Standard deviation | Minimum | Maximum | Robust CV | CV |
| --- | --- | --- | --- | --- | --- | --- | --- |
| greenlee | 0.3567 ± 0.0209 A | 0.1095 A | 1.475 A | 0.01084 A | 46.2 A | 0.8143 | 4.135 |
| entes | 69.313 ± 0.594 A | 60.1 A | 41.99 A | 5.892 A | 196.8 A | 0.6982 | 0.6059 |
| circutor | 0.030033 ± 0.000214 A | 0.0291 A | 0.01517 A | 0.00304 A | 0.07517 A | 0.6255 | 0.505 |

## Ranking

| Rank | Ammeter | Method | Robust CV | 95% interval | Run ID |
| --- | --- | --- | --- | --- | --- |
| 1 | circutor | Rogowski coil integration | 0.6255 | 0.6015 to 0.6475 | 20261221T204249Z-circutor-003973 |
| 2 | entes | Hall effect | 0.6982 | 0.6782 to 0.7182 | 20261221T204158Z-entes-9a0fe8 |
| 3 | greenlee | Ohm's law | 0.8143 | 0.788 to 0.8386 | 20261221T204107Z-greenlee-da2c73 |

Ranked by relative precision: the robust CV (coefficient of variation) is the spread relative to the size of the readings, so ammeters of different scales can be compared. Lower is more reliable. Intervals: bootstrap, percentile method, 2000 resamples, seed 12345.

## Accuracy and emulator limits

These figures show precision only: how closely repeated readings agree. The true value of the current is not known, so trueness, how close the readings are to it, cannot be assessed (ISO 5725). With the supplied emulators, each reading is a new random value, not a repeat measurement of one fixed current. The ranking then describes the emulators, not the real products.
