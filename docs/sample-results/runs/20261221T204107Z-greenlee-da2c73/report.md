# Test run 20261221T204107Z-greenlee-da2c73

**Status:** completed

## Ammeter

| | |
|---|---|
| Name | greenlee |
| Type | greenlee |
| Method | Ohm's law |
| Address | localhost:5000 |
| Command | MEASURE_GREENLEE -get_measurement |

## Sampling settings

| | |
|---|---|
| Samples | 5000 |
| Duration | 50 s |
| Frequency | 100 Hz |
| Request timeout | 1 s |

## Statistics

| | |
|---|---|
| Successful readings | 5000 |
| Mean ± standard uncertainty | 0.3567 ± 0.0209 A |
| Median | 0.1095 A |
| Standard deviation | 1.475 A |
| Minimum | 0.01084 A |
| Maximum | 46.2 A |

## Consistency

| | |
|---|---|
| Robust CV | 0.8143 |
| CV | 4.135 |
| Median absolute deviation | 0.06012 A |

CV: coefficient of variation, the spread relative to the size of the readings. Lower is more consistent. The robust CV is little affected by a few extreme readings.

## Timing

| | |
|---|---|
| Started | 2026-12-21T20:41:07.877528+00:00 |
| Finished | 2026-12-21T20:41:57.877782+00:00 |
| Duration | 50.0003 s |
| Achieved frequency | 100 Hz |
| Mean lateness | 0.148 ms |
| Maximum lateness | 7.782 ms |

## Errors

| | |
|---|---|
| Samples taken | 5000 of 5000 |
| Failed readings | 0 |

## Accuracy limit

These figures show precision only: how closely repeated readings agree. The true value of the current is not known, so trueness, how close the readings are to it, cannot be assessed (ISO 5725).
