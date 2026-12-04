"""Cercospora leaf spot (CLS) of sugar beet: daily infection values and risk.

The model as the ACREE platform computed it (v2 PHP scripts `cls_algo*.php`, ported to TypeScript in v3 and here to
Python, step for step):

1. Hourly means of relative humidity (%) and air temperature (degrees F) for every local clock hour, each rounded to
   a whole number. An hour without readings is 0, and a humidity of 0 means "missing".
2. Final hourly values for day D: the window runs from D-1 19:00 to D+1 04:00 (34 hours). Six missing hours in a row
   anywhere in the window make D "bad data" (no final values). Otherwise every gap inside D is filled linearly from
   the nearest present hours, at most five hours away on either side, and rounded.
3. Daily infection value: the hours of D whose final humidity is strictly above the threshold (80 % by default);
   their mean temperature (rounded) and their number look up the infection table (55-105 degrees F, 1-24 hours).
   No such hour gives 0; a pair missing from the table gives no value for the day.
4. Two-day value of D = the daily values of D-2 plus D-1. Risk on the two-day value: below 4 low, 4-6 moderate,
   above 6 high.

Quirks of the original are kept on purpose, so results match the stored values: a left neighbour at the very first
hour of the window counts as missing, points interpolated past the end of the day are appended, and only the first
24 values are used.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from ._util import add_days, days_between, php_round, read_package_csv

DEFAULT_THRESHOLD = 80.0          # % relative humidity; hours strictly above it count as humid
DEFAULT_TIMEZONE = "America/Denver"  # the local day and clock hours the model is defined on (western Nebraska)


@dataclass(frozen=True)
class HourValue:
    """Hourly mean relative humidity (%) and temperature (degrees F), whole numbers; h == 0 means missing."""
    h: int
    t: int


MISSING = HourValue(0, 0)

HourlySeries = Mapping[date, list]  # local date -> 24 HourValue (index = clock hour)


@dataclass(frozen=True)
class CercosporaDay:
    day: date
    infection_value: Optional[int]   # None: the temperature/hours pair is not in the table (no value that day)
    two_day_value: Optional[int]     # daily values of the two previous days; None when infection_value is None
    invalid_hours: int               # 24 = bad data (six missing hours in a row in the window)
    humid_hours: int
    mean_temp_f: Optional[int]       # rounded mean temperature of the humid hours

    @property
    def risk(self) -> str:
        return risk(self)


# ---- lookup table ---------------------------------------------------------------------------------------------------

def load_infection_table(path: Optional[str] = None) -> dict:
    """The infection table as {(temperature_f, humid_hours): value}. Without a path: the table shipped with the
    package (data/cercospora_infection_table.csv, 1,224 entries, 55-105 degrees F x 1-24 hours)."""
    if path is None:
        rows = read_package_csv("cercospora_infection_table.csv")
    else:
        import csv
        with open(path, newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
    return {(int(r["temperature_f"]), int(r["humid_hours"])): int(r["infection_value"]) for r in rows}


# ---- step 1: hourly means -------------------------------------------------------------------------------------------

def hourly_means(readings: Iterable[tuple], timezone: str = DEFAULT_TIMEZONE) -> dict:
    """Hourly means per local clock hour from raw readings.

    readings: (timestamp, relative_humidity_percent, temperature_f) tuples. A timestamp without a time zone is taken
    to be UTC. Readings with a missing value (None) are skipped. Returns {local date: [24 HourValue]}.
    """
    tz = ZoneInfo(timezone)
    acc: dict = defaultdict(lambda: ([], []))
    for ts, rh, temp in readings:
        if rh is None or temp is None:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ZoneInfo("UTC"))
        local = ts.astimezone(tz)
        hums, temps = acc[(local.date(), local.hour)]
        hums.append(float(rh))
        temps.append(float(temp))
    out: dict = {}
    for (d, hour), (hums, temps) in acc.items():
        out.setdefault(d, [MISSING] * 24)
        out[d][hour] = HourValue(php_round(sum(hums) / len(hums)), php_round(sum(temps) / len(temps)))
    return out


# ---- step 2: final (interpolated) values ---------------------------------------------------------------------------

def _hours_of(hourly: HourlySeries, day: date) -> list:
    return list(hourly.get(day) or [MISSING] * 24)


def _between(left: HourValue, right: HourValue, n: int) -> list:
    """n points between left and right, rounded; only gaps of 1-5 hours are filled (original calcMissingData)."""
    if n < 1 or n > 5:
        return []
    return [HourValue(php_round(left.h + (k / (n + 1)) * (right.h - left.h)),
                      php_round(left.t + (k / (n + 1)) * (right.t - left.t))) for k in range(1, n + 1)]


def final_values(hourly: HourlySeries, day: date) -> Optional[list]:
    """The 24 final hourly values of `day`, or None when the day is bad data."""
    data = _hours_of(hourly, add_days(day, -1))[19:] + _hours_of(hourly, day) + _hours_of(hourly, add_days(day, 1))[:5]
    d0 = 5  # index of `day` 00:00 in the window
    run = 0
    for i, v in enumerate(data):
        if v.h == 0:
            run = run + 1 if i > 0 and data[i - 1].h == 0 else 1
        if run == 6:
            return None
    out: list = []
    next_target = 0
    for i in range(d0, d0 + 24):
        cur = data[i]
        if cur.h != 0:
            out.append(cur)
        if i < next_target or cur.h != 0:
            continue
        left = next((i - k for k in range(1, 6) if 0 <= i - k < len(data) and data[i - k].h != 0), None)
        right = next((i + k for k in range(1, 6) if i + k < len(data) and data[i + k].h != 0), None)
        if left == 0:      # original quirk: a neighbour at window index 0 counted as missing (PHP: 0 != NULL is false)
            left = None
        if left is not None and right is not None:
            pts = _between(data[left], data[right], right - left - 1)
            if i != d0:
                out.extend(pts)
            elif left < d0:
                out.extend(pts[d0 - left - 1:])
        if right is not None:
            next_target = right
    return out[:24] if len(out) >= 24 else None


# ---- step 3: daily value --------------------------------------------------------------------------------------------

def daily_value(final: Optional[list], table: Mapping, threshold: float = DEFAULT_THRESHOLD) -> tuple:
    """(infection value or None, humid hours, rounded mean temperature or None)."""
    if not final:
        return 0, 0, None   # bad data: the original stored 0 for these days
    humid = [v for v in final if v.h > threshold]
    if not humid:
        return 0, 0, None
    mean_t = php_round(sum(v.t for v in humid) / len(humid))
    return table.get((mean_t, len(humid))), len(humid), mean_t


# ---- step 4: days, two-day value, risk ------------------------------------------------------------------------------

def compute(hourly: HourlySeries, start: date, end: date, threshold: float = DEFAULT_THRESHOLD,
            table: Optional[Mapping] = None) -> list:
    """Every day from start to end (local dates, both included). Include the day before `start` and the day after
    `end` in `hourly` when you have them: the window of a day reaches 5 hours into each neighbour, and the two-day
    value of the first two days needs the days before `start` (computed as 0 when not in the range)."""
    table = table if table is not None else load_infection_table()
    rows, by_day = [], {}
    for d in days_between(start, end):
        final = final_values(hourly, d)
        value, humid_hours, mean_t = daily_value(final, table, threshold)
        two_day = None if value is None else (by_day.get(add_days(d, -2)) or 0) + (by_day.get(add_days(d, -1)) or 0)
        by_day[d] = value
        rows.append(CercosporaDay(d, value, two_day, 0 if final else 24, humid_hours, mean_t))
    return rows


def risk(day: Optional[CercosporaDay]) -> str:
    """low (< 4), moderate (4-6), high (> 6) on the two-day value; bad_data; missing."""
    if day is None or day.two_day_value is None:
        return "missing"
    if day.two_day_value == 0 and day.invalid_hours == 24:
        return "bad_data"
    return "high" if day.two_day_value > 6 else "moderate" if day.two_day_value >= 4 else "low"


def compute_from_readings(readings: Iterable[tuple], start: Optional[date] = None, end: Optional[date] = None,
                          threshold: float = DEFAULT_THRESHOLD, timezone: str = DEFAULT_TIMEZONE,
                          table: Optional[Mapping] = None) -> list:
    """Raw readings -> daily results. Without start/end: every day that has readings."""
    hourly = hourly_means(readings, timezone)
    if not hourly:
        return []
    start = start or min(hourly)
    end = end or max(hourly)
    return compute(hourly, start, end, threshold, table)


def parse_timestamp(text: str) -> datetime:
    """ISO 8601 ('2026-07-01T14:05:00Z', '2026-07-01 14:05:00-06:00', '2026-07-01 14:05:00') or epoch seconds."""
    text = text.strip()
    if text.replace(".", "", 1).isdigit():
        return datetime.fromtimestamp(float(text), ZoneInfo("UTC"))
    return datetime.fromisoformat(text.replace("Z", "+00:00"))
