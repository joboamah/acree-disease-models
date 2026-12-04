"""Small helpers shared by the models."""
from __future__ import annotations

import csv
import math
from datetime import date, timedelta
from importlib import resources
from typing import Iterator


def php_round(value: float) -> int:
    """Round like PHP's round(): pre-round to 15 significant digits (so 72.4999999999 from a unit conversion counts
    as 72.5), then round half away from zero. The original model (PHP) rounded this way, and Python's round() does
    not (it rounds half to even), so results would differ on exact halves."""
    p = float(f"{value:.15g}")
    r = math.floor(abs(p) + 0.5)
    return int(-r if p < 0 else r)


def add_days(day: date, n: int) -> date:
    return day + timedelta(days=n)


def days_between(start: date, end: date) -> Iterator[date]:
    """Every day from start to end, both included."""
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def read_package_csv(name: str) -> list[dict[str, str]]:
    """Rows of a CSV file shipped in acree_disease/data."""
    with resources.files("acree_disease").joinpath("data", name).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))
