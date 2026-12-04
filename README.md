# ACREE disease models: Cercospora leaf spot and white mold

The crop-disease risk models of the ACREE platform (UNL Panhandle Research, Extension and Education Center) as a small,
self-contained Python package. Give it sensor data (CSV or Python values) and it returns the results. No database,
no logins, no network access, and no dependencies outside the Python standard library.

| Model | Status |
|---|---|
| **Cercospora leaf spot** (sugar beet), daily infection value, two-day value and risk | Complete. Step-for-step rebuild of the platform's algorithm, with its published infection table; checked against the platform's stored results (see *Validation*). |
| **White mold** (Sclerotinia), weekly factor scores and a combined index | Generic. The platform's factor-scoring table is included; give any subset of its five factors and combine the scores by sum, mean or your own weights. According to the project's 2020 and 2021 reports, the index was the weekly total score of the NebGuide G1786 worksheet (11 factors). The platform's stored table covers five of them, and the program that computed the index was not kept, so this package does not reproduce the stored 2020 values. |
| **Any factor-scoring model** | `acree-disease score` runs the same engine on a scoring table of your own (any factors, any ranges). |

## Install and run

Python 3.9 or newer. On Windows also `pip install tzdata` (time-zone data).

```bash
pip install .                       # or run without installing: PYTHONPATH=src python -m acree_disease ...
acree-disease cercospora examples/sample_readings.csv --from 2026-07-01 --to 2026-07-14 -o cercospora.csv
acree-disease white-mold examples/sample_weeks.csv -o white_mold.csv
acree-disease white-mold examples/sample_weeks.csv --method mean --thresholds 2,3 -o white_mold.csv
acree-disease score my_inputs.csv --table my_scoring_table.csv --id-column site -o scores.csv
python -m unittest discover -s tests          # tests (PYTHONPATH=src if not installed)
```

The `examples/` folder holds **synthetic** data made by `examples/make_sample_data.py` (not real sensor data) and the
outputs the commands above produce from it.

## Cercospora leaf spot

### Input

A CSV with one row per sensor reading (any interval, e.g. every 15 minutes):

| Column (default name) | Meaning |
|---|---|
| `timestamp` | ISO 8601 (`2026-07-01T14:05:00Z`, `2026-07-01 08:05:00-06:00`) or epoch seconds. Without a time zone: UTC. |
| `relative_humidity` | air relative humidity, % |
| `temperature_f` | air temperature, °F (`--temp-unit C` for °C) |

Other column names: `--timestamp-column`, `--rh-column`, `--temp-column`. Empty, `NA` or `null` values are skipped.

Options: `--threshold` (humidity above which an hour counts as humid; default 80 %), `--timezone` (the local day and
clock hours; default `America/Denver`), `--from` / `--to` (days to report; default all days with readings),
`--table` (another infection table with the same columns).

The platform's scripts grouped Dragino and METOS readings by UTC day and Colorado State University readings by
local day; use `--timezone UTC` to reproduce the former.

Include readings from the day before `--from` and the day after `--to` when you have them: each day's gap filling
looks 5 hours into the neighbouring days, and the two-day value needs the two days before.

### Output

One row per day:

| Column | Meaning |
|---|---|
| `date` | local date |
| `infection_value` | daily infection value from the table (0–7); empty when the temperature/hours pair is not in the table |
| `two_day_value` | sum of the daily values of the **two previous days** (days before `--from` count as 0) |
| `risk` | on the two-day value: `low` (< 4), `moderate` (4–6), `high` (> 6); `bad_data`; `missing` |
| `humid_hours` | hours of the day with humidity above the threshold |
| `mean_temp_f` | their mean temperature, rounded (°F) |
| `invalid_hours` | 24 when the day is bad data (six missing hours in a row), else 0 |

The platform showed a day's values on the next day (the value for day D is known only after D ends).

### The algorithm

1. **Hourly means.** Relative humidity and temperature are averaged for every local clock hour and rounded to whole
   numbers. An hour without readings is missing (stored as humidity 0).
2. **Gap filling.** For day D the window runs from D−1 19:00 to D+1 04:00. Six missing hours in a row anywhere in
   that window make D *bad data*. Otherwise each missing hour of D is filled by linear interpolation between the
   nearest present hours, at most five hours away on either side, and rounded.
3. **Daily infection value.** Count the hours of D whose humidity is strictly above the threshold, take the rounded
   mean temperature of those hours, and look up (temperature, hours) in the infection table (55–105 °F × 1–24 hours,
   `src/acree_disease/data/cercospora_infection_table.csv`). No humid hour gives 0; a pair outside the table gives
   no value.
4. **Two-day value and risk.** The two-day value of D is the sum of the daily values of D−2 and D−1; the risk class is
   taken from it.

Rounding is PHP's (`round()`: half away from zero, after rounding to 15 significant digits), because the platform's
original code was PHP; Python's own `round()` rounds halves to even and would change some results. Three quirks of the
original are kept on purpose so results match it: a neighbour at the very first hour of the window counts as missing,
values interpolated past the end of the day are appended, and only the first 24 values are used. They are marked in
the code.

### Validation

Checked against the platform's stored results for 2022–2024 (its own hourly means as input):

- **Gap-filled hourly values:** identical on 7,956 of 7,957 complete days (99.99 %).
- **Daily infection values:** identical on 86.4 % of 7,320 complete days with the default threshold of 80 %, and on
  91.8 % with the best of 70, 80 and 82 %. The platform's scripts used different thresholds for different sensor
  types and periods, and later overwrote some of their inputs, so no single setting reproduces every stored day.

### Python

```python
from datetime import date
from acree_disease import cercospora

readings = [(timestamp, rh_percent, temp_f), ...]          # timezone-aware datetimes, or UTC
days = cercospora.compute_from_readings(readings, date(2026, 7, 1), date(2026, 7, 14))
for d in days:
    print(d.day, d.infection_value, d.two_day_value, d.risk)

# or from hourly means you already have: {date: [24 x cercospora.HourValue(rh, temp_f)]}
days = cercospora.compute(hourly, date(2026, 7, 1), date(2026, 7, 14), threshold=80)
```

## White mold, and factor scoring in general

### The scoring table

The platform's white mold table (`src/acree_disease/data/white_mold_factor_scores.csv`):

| Factor | Input column (or the factor name) | Scores |
|---|---|---|
| `WEEK_RF` | `rainfall_in`: rainfall, inches per week | 0–0.10 → 1, 0.11–0.50 → 2, 0.51–1.00 → 3, > 1.00 → 4 |
| `WEEK_TEMP` | `mean_temp_f`: weekly mean temperature, °F | ≤ 64 → 1, 64.1–70 → 2, 70.1–82 → 3, > 82 → 4 |
| `WEEK_RH` | `mean_rh`: weekly mean relative humidity, % | < 26 → 1, 26–50.9 → 2, 51–75.9 → 3, ≥ 76 → 4 |
| `WEEK_IRRIGATION` | `irrigation_in`: irrigation, inches per week | ≤ 1.40 → 1, 1.41–1.80 → 2, 1.81–2.20 → 3, > 2.20 → 4 |
| `ROTATION` | `rotation_years`: years between host crops | 0–2 → 2, 3–10 → 1 |

A value in a gap between two ranges (e.g. 0.105 in) scores with the next range up, as rounding to the table's two
decimals would give. A value outside all ranges, or an empty cell, gets no score.

### You don't need all five factors

Give whichever factors you have; every row reports `factors_used` and `factors_missing`. The scores are combined from
the factors present:

| Option | Index |
|---|---|
| `--method sum` (default) | sum of the available scores |
| `--method mean` | mean of the available scores (1–4 scale), comparable between rows with different factors |
| `--weights w.csv` | weights (`factor,weight`) applied in either method; unlisted factors weigh 1 |
| `--require-all` | no index unless every factor has a score |
| `--thresholds LOW,HIGH` | risk class: low (< LOW), moderate, high (> HIGH). None by default |

Choose thresholds that fit the method you use (for example 2 and 3 on the mean). The platform showed risk classes at
25 and 35 on its own weekly index. According to the project's 2020 and 2021 reports, the index was the weekly total score of the NebGuide G1786 worksheet (11 factors). The platform's stored table covers five of them, and the program that computed the index was not kept, so this package does not reproduce the stored 2020 values. A plain sum of the five
scores is at most 18, so the 25 and 35 thresholds are kept in the code only for reference
(`white_mold.PLATFORM_THRESHOLDS`).

### Your own scoring model

Any table with the columns `factor, range_min, range_max, score` (and an optional `unit`) works:

```bash
acree-disease score inputs.csv --table my_table.csv --id-column site --method mean --thresholds 2,3
```

The input CSV has an id column and one column per factor, named as in the table.

### Python

```python
from datetime import date
from acree_disease import white_mold, scoring

week = white_mold.WeekInputs(date(2026, 7, 6), rainfall_in=0.6, mean_temp_f=72)      # any subset
scores = white_mold.week_scores(week)                  # {factor: score or None}
c = white_mold.combine_week(scores, method="mean")     # c.index, c.used, c.missing
print(c.index, scoring.classify(c.index, 2, 3))

table = scoring.ScoreTable.from_csv("my_table.csv")    # your own model
c = scoring.combine(table.score_all({"LEAF_WET_H": 10}))
```

`white_mold.weekly_weather(readings)` gives weekly mean temperature and humidity from raw readings (plain means of all
readings in the week).

## Files

```
src/acree_disease/
  cercospora.py                      the Cercospora model
  white_mold.py                      white mold inputs, on the scoring engine
  scoring.py                         generic factor-scoring engine (tables, combine, risk classes)
  cli.py, __main__.py                command line
  _util.py                           PHP-compatible rounding, dates, packaged tables
  data/cercospora_infection_table.csv   infection table: temperature_f, humid_hours, infection_value (1,224 rows)
  data/white_mold_factor_scores.csv     factor, range_min, range_max, score, unit (18 rows)
tests/                               unit tests (python -m unittest)
examples/                            synthetic inputs, their outputs, the generator script, a weights file example
```

## Provenance

The Cercospora algorithm was rebuilt from the ACREE platform's PHP implementation and its TypeScript port, and the two
tables were exported from the platform's model tables.

Licence: see LICENSE.
