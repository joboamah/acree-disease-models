"""White mold (Sclerotinia) weekly risk factors, on the generic scoring engine (scoring.py).

What is known from the ACREE platform:
- a factor-scoring table (data/white_mold_factor_scores.csv): weekly rainfall, weekly mean temperature, weekly mean
  relative humidity and weekly irrigation each score 1-4, crop rotation (years between host crops) scores 1-2;
- a weekly white mold index, stored for the 2020 season with values of 21-34, and risk classes on it: below 25 low,
  25-35 moderate, above 35 high.

How the index was computed: according to the project's 2020 and 2021 reports, the index was the weekly total score
of the NebGuide G1786 worksheet (11 factors). The platform's stored table covers five of them, and the program that
computed the index was not kept, so this package does not reproduce the stored 2020 values (a plain sum of the five
scores is at most 18). So this module is generic:
- give any subset of the factors; the ones you leave out are skipped and reported;
- combine with a plain sum (default), a mean, or weights of your choice;
- risk classes are applied only with thresholds you choose; the platform's 25 / 35 belong to the 11-factor worksheet
  total and are kept as PLATFORM_THRESHOLDS for reference only.
Nothing here claims to reproduce the stored 2020 values.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Iterable, Mapping, Optional
from zoneinfo import ZoneInfo

from .scoring import Combined, ScoreTable, classify, combine

TABLE_FILE = "white_mold_factor_scores.csv"
FACTORS = ("WEEK_RF", "WEEK_TEMP", "WEEK_RH", "WEEK_IRRIGATION", "ROTATION")
FACTOR_LABELS = {
    "WEEK_RF": "rainfall (in per week)",
    "WEEK_TEMP": "mean temperature (deg F)",
    "WEEK_RH": "mean relative humidity (%)",
    "WEEK_IRRIGATION": "irrigation (in per week)",
    "ROTATION": "years between host crops",
}
# Input names accepted for the built-in factors (CSV columns or keyword arguments).
ALIASES = {"rainfall_in": "WEEK_RF", "mean_temp_f": "WEEK_TEMP", "mean_rh": "WEEK_RH",
           "irrigation_in": "WEEK_IRRIGATION", "rotation_years": "ROTATION"}
# The platform's risk classes on its own weekly index (below 25 low, above 35 high). Reference only: see above.
PLATFORM_THRESHOLDS = (25, 35)
LOW_BELOW, HIGH_ABOVE = PLATFORM_THRESHOLDS


def load_factor_table(path: Optional[str] = None) -> ScoreTable:
    """The scoring table: the built-in white mold table, or any table with the same columns."""
    return ScoreTable.from_csv(path) if path else ScoreTable.packaged(TABLE_FILE)


def score(factor: str, value: Optional[float], table: Optional[ScoreTable] = None):
    """Score of one factor value (None when missing or outside the table's ranges)."""
    return (table or load_factor_table()).score(factor, value)


@dataclass
class WeekInputs:
    """One week's inputs. Any field may be None: that factor is then skipped."""
    week_start: date
    rainfall_in: Optional[float] = None
    mean_temp_f: Optional[float] = None
    mean_rh: Optional[float] = None
    irrigation_in: Optional[float] = None
    rotation_years: Optional[float] = None
    extra: dict = field(default_factory=dict)   # values of other factors, for your own scoring tables

    def values(self) -> dict:
        v = {ALIASES[k]: getattr(self, k) for k in ALIASES}
        v.update(self.extra)
        return v


@dataclass
class WeekScores:
    week_start: date
    inputs: WeekInputs
    scores: dict = field(default_factory=dict)   # factor -> score or None

    @property
    def complete(self) -> bool:
        return all(s is not None for s in self.scores.values())

    @property
    def missing(self) -> tuple:
        return tuple(f for f, s in self.scores.items() if s is None)


def week_scores(week: WeekInputs, table: Optional[ScoreTable] = None) -> WeekScores:
    table = table or load_factor_table()
    return WeekScores(week.week_start, week, table.score_all(week.values()))


def weekly_index(scores: WeekScores, weights: Optional[Mapping[str, float]] = None, method: str = "sum",
                 require_all: bool = False) -> Optional[float]:
    """Combined index of the factors that have a score (see scoring.combine). Not the platform's formula."""
    return combine_week(scores, weights, method, require_all).index


def combine_week(scores: WeekScores, weights: Optional[Mapping[str, float]] = None, method: str = "sum",
                 require_all: bool = False) -> Combined:
    return combine(scores.scores, method, weights, tuple(scores.scores) if require_all else None)


def risk(index: Optional[float], thresholds: tuple = PLATFORM_THRESHOLDS) -> str:
    """Risk class: below thresholds[0] low, above thresholds[1] high. Pass thresholds that fit your index."""
    return classify(index, thresholds[0], thresholds[1])


def weekly_weather(readings: Iterable[tuple], week_starts_on: int = 0, timezone: str = "America/Denver") -> dict:
    """Weekly mean temperature (deg F) and mean relative humidity (%) from raw readings.

    readings: (timestamp, relative_humidity_percent, temperature_f) tuples (a timestamp without a time zone is UTC).
    week_starts_on: 0 = Monday ... 6 = Sunday. Returns {week start date: (mean_temp_f, mean_rh, readings)}.
    """
    tz = ZoneInfo(timezone)
    acc: dict = defaultdict(lambda: [0.0, 0.0, 0])
    for ts, rh, temp in readings:
        if rh is None or temp is None:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=ZoneInfo("UTC"))
        d = ts.astimezone(tz).date()
        start = d - timedelta(days=(d.weekday() - week_starts_on) % 7)
        a = acc[start]
        a[0] += float(temp)
        a[1] += float(rh)
        a[2] += 1
    return {k: (v[0] / v[2], v[1] / v[2], v[2]) for k, v in sorted(acc.items())}
