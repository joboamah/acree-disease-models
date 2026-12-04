"""Generic factor-scoring risk model: score each factor value from a range table, then combine the scores.

A scoring table is a CSV with the columns  factor, range_min, range_max, score  (and an optional unit). Any factors,
any number of ranges. The white mold table shipped with the package is one such table; you can use your own.

Range rule: a value gets the score of the first range (in order of range_min) whose range_max it does not exceed, so a
value in a gap between two ranges scores with the next range up. Values below the first range_min or above the last
range_max get no score (None).

Combining: only the factors that have a score are used; missing ones are reported, not guessed.
  sum      sum of the scores (each times its weight, if weights are given)
  mean     weighted mean of the scores, so results stay comparable when some factors are missing
Risk classes are applied only when you give thresholds; no default scale is assumed.
"""
from __future__ import annotations

import csv
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Mapping, Optional

from ._util import read_package_csv


@dataclass(frozen=True)
class Range:
    factor: str
    range_min: float
    range_max: float
    score: float
    unit: str = ""


class ScoreTable:
    """Ranges per factor, sorted by range_min."""

    def __init__(self, rows):
        by: dict = defaultdict(list)
        for r in rows:
            by[r["factor"].strip()].append(Range(r["factor"].strip(), float(r["range_min"]), float(r["range_max"]),
                                                 float(r["score"]), (r.get("unit") or "").strip()))
        if not by:
            raise ValueError("the scoring table has no rows")
        self.ranges = {k: sorted(v, key=lambda x: x.range_min) for k, v in by.items()}

    @classmethod
    def from_csv(cls, path: str) -> "ScoreTable":
        with open(path, newline="", encoding="utf-8") as f:
            return cls(list(csv.DictReader(f)))

    @classmethod
    def packaged(cls, name: str) -> "ScoreTable":
        return cls(read_package_csv(name))

    @property
    def factors(self) -> tuple:
        return tuple(self.ranges)

    def unit(self, factor: str) -> str:
        return self.ranges[factor][0].unit

    def score(self, factor: str, value: Optional[float]):
        """Score of one value; None for a missing value, an out-of-range value or a factor not in the table."""
        if value is None or factor not in self.ranges:
            return None
        ranges = self.ranges[factor]
        if value < ranges[0].range_min:
            return None
        for r in ranges:
            if value <= r.range_max:
                return int(r.score) if float(r.score).is_integer() else r.score
        return None

    def score_all(self, values: Mapping[str, Optional[float]]) -> dict:
        """{factor: score or None} for every factor of the table (absent values score None)."""
        return {f: self.score(f, values.get(f)) for f in self.factors}


@dataclass
class Combined:
    index: Optional[float]
    used: tuple = ()                       # factors that had a score
    missing: tuple = ()                    # factors without a score
    method: str = "sum"
    scores: dict = field(default_factory=dict)


def combine(scores: Mapping[str, Optional[float]], method: str = "sum", weights: Optional[Mapping[str, float]] = None,
            require: Optional[tuple] = None) -> Combined:
    """Combine factor scores.

    method: "sum" or "mean" (weighted mean). weights: optional {factor: weight}; a factor without a weight counts
    with weight 1. require: factors that must all have a score, else the index is None (default: none required).
    """
    if method not in ("sum", "mean"):
        raise ValueError("method must be 'sum' or 'mean'")
    used = tuple(f for f, s in scores.items() if s is not None)
    missing = tuple(f for f, s in scores.items() if s is None)
    w = lambda f: float((weights or {}).get(f, 1.0))
    if not used or (require and any(scores.get(f) is None for f in require)):
        return Combined(None, used, missing, method, dict(scores))
    total = sum(w(f) * scores[f] for f in used)
    if method == "mean":
        wsum = sum(w(f) for f in used)
        total = total / wsum if wsum else None
    return Combined(total, used, missing, method, dict(scores))


def classify(index: Optional[float], low_below: float, high_above: float) -> str:
    """low (index < low_below), moderate, high (index > high_above); missing when there is no index."""
    if index is None:
        return "missing"
    return "high" if index > high_above else "moderate" if index >= low_below else "low"
