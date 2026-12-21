# Sample results (DEL-3)

Three runs, one for each ammeter, and their comparison, copied from `results/` after the tests passed. Each run took 5,000 readings at 100 Hz (50 s), with the committed `config/config.yaml` and these commands:

```sh
python -m src run --count 5000 --frequency 100
python -m src compare 20261221T204107Z-greenlee-da2c73 20261221T204158Z-entes-9a0fe8 20261221T204249Z-circutor-003973
```

The number of readings was chosen before the runs, and the runs and the comparison were made once (specification, Q16).

## Verdict

**CIRCUTOR (Rogowski coil integration) is the most reliable**, with the lowest robust CV, and its 95% confidence interval does not overlap the next one's. Full report: [comparisons/20261221T204358Z-compare-add1cd/report.md](comparisons/20261221T204358Z-compare-add1cd/report.md).

| Rank | Ammeter | Method | Mean ± standard uncertainty | Median | Robust CV | 95% interval | CV |
|---|---|---|---|---|---|---|---|
| 1 | CIRCUTOR | Rogowski coil integration | 0.030033 ± 0.000214 A | 0.0291 A | 0.6255 | 0.6015 to 0.6475 | 0.505 |
| 2 | ENTES | Hall effect | 69.313 ± 0.594 A | 60.1 A | 0.6982 | 0.6782 to 0.7182 | 0.6059 |
| 3 | Greenlee | Ohm's law | 0.3567 ± 0.0209 A | 0.1095 A | 0.8143 | 0.788 to 0.8386 | 4.135 |

![Robust CV with confidence intervals](comparisons/20261221T204358Z-compare-add1cd/plots/robust_cv.png)

## What the results show

- **The ammeters differ in scale by a factor of over 2,000** (medians 0.029 A to 60 A), so only relative figures can be compared. The [box plot](comparisons/20261221T204358Z-compare-add1cd/plots/comparison_boxplot.png) divides each reading by its run's median to put them on one axis.
- **Greenlee shows why the ranking uses the robust CV.** It divides a voltage by a resistance that can be as small as 0.1 Ω, so a few readings are over 100 times its median (maximum 46.2 A against a median of 0.11 A). Its ordinary CV is 4.1, against 0.5 and 0.6 for the others, driven by those few readings; its robust CV, 0.81, measures the spread of the typical readings. It ranks last either way.
- **The order matches the emulators' formulas.** CIRCUTOR adds up 10 random voltages, which averages out part of their spread; ENTES multiplies two random values; Greenlee divides by one. A simulation of the formulas with many more readings gives robust CVs of about 0.61, 0.71 and 0.81, inside each interval above.
- **Timing was precise.** Across all 15,000 readings, the mean lateness was 0.15 ms and the largest 7.8 ms, and each run lasted 50.000 s; no reading failed. See the [timing plots](runs/20261221T204107Z-greenlee-da2c73/plots/timing.png).
- **These are precision figures only.** The emulators give no true current, so accuracy cannot be assessed, and each reading is a new random value, so the ranking describes the emulators, not the real products.

## Files

| Folder | Content |
|---|---|
| [runs/20261221T204107Z-greenlee-da2c73/](runs/20261221T204107Z-greenlee-da2c73/report.md) | Greenlee: `run.json`, `readings.csv`, `report.md`, plots |
| [runs/20261221T204158Z-entes-9a0fe8/](runs/20261221T204158Z-entes-9a0fe8/report.md) | ENTES |
| [runs/20261221T204249Z-circutor-003973/](runs/20261221T204249Z-circutor-003973/report.md) | CIRCUTOR |
| [comparisons/20261221T204358Z-compare-add1cd/](comparisons/20261221T204358Z-compare-add1cd/report.md) | the comparison: `comparison.json`, `comparison.csv`, `report.md`, box plot and robust CV plot |

`python -m src show RUN_ID --config <a config whose results_dir is docs/sample-results>` loads these runs like any others.
