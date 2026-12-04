"""Command line: CSV in, CSV out.

  acree-disease cercospora readings.csv -o cercospora_daily.csv [--threshold 80] [--timezone America/Denver]
                                         [--from 2026-07-01 --to 2026-07-31] [--table my_table.csv]
  acree-disease white-mold weeks.csv -o white_mold_weekly.csv [--method sum|mean] [--weights w.csv] [--thresholds LOW,HIGH]
  acree-disease score inputs.csv --table my_table.csv -o scores.csv  [same options]

Input formats are described in the README.
"""
from __future__ import annotations

import argparse
import csv
import sys
from datetime import date
from typing import Optional

from . import cercospora, scoring, white_mold


def _float(v: Optional[str]) -> Optional[float]:
    v = (v or "").strip()
    return float(v) if v not in ("", "NA", "NaN", "nan", "null", "None") else None


def _readings(path: str, ts_col: str, rh_col: str, temp_col: str, temp_unit: str):
    with open(path, newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=2):
            try:
                ts = cercospora.parse_timestamp(row[ts_col])
            except (KeyError, ValueError) as e:
                raise SystemExit(f"{path} line {i}: bad or missing timestamp ({e})")
            rh, temp = _float(row.get(rh_col)), _float(row.get(temp_col))
            if temp is not None and temp_unit == "C":
                temp = temp * 9 / 5 + 32
            yield ts, rh, temp


def _open_out(path: Optional[str]):
    return open(path, "w", newline="", encoding="utf-8") if path else sys.stdout


def cmd_cercospora(a) -> None:
    table = cercospora.load_infection_table(a.table)
    days = cercospora.compute_from_readings(
        _readings(a.input, a.timestamp_column, a.rh_column, a.temp_column, a.temp_unit),
        date.fromisoformat(a.date_from) if a.date_from else None,
        date.fromisoformat(a.date_to) if a.date_to else None,
        a.threshold, a.timezone, table)
    out = _open_out(a.output)
    w = csv.writer(out)
    w.writerow(["date", "infection_value", "two_day_value", "risk", "humid_hours", "mean_temp_f", "invalid_hours"])
    for d in days:
        w.writerow([d.day.isoformat(), "" if d.infection_value is None else d.infection_value,
                    "" if d.two_day_value is None else d.two_day_value, d.risk, d.humid_hours,
                    "" if d.mean_temp_f is None else d.mean_temp_f, d.invalid_hours])
    if a.output:
        out.close()
        print(f"{len(days)} days written to {a.output}", file=sys.stderr)


def cmd_score(a) -> None:
    """Factor scoring with any table (white-mold = the built-in white mold table)."""
    table = white_mold.load_factor_table(a.table)
    weights = None
    if a.weights:
        with open(a.weights, newline="", encoding="utf-8") as f:
            weights = {r["factor"]: float(r["weight"]) for r in csv.DictReader(f)}
    thresholds = None
    if a.thresholds:
        try:
            lo, hi = (float(x) for x in a.thresholds.split(","))
        except ValueError:
            raise SystemExit("--thresholds takes two numbers: LOW,HIGH (e.g. 8,12)")
        thresholds = (lo, hi)
    aliases = {v: k for k, v in white_mold.ALIASES.items()}   # factor -> alias column name
    out = _open_out(a.output)
    w = csv.writer(out)
    w.writerow([a.id_column] + [f"score_{f}" for f in table.factors] + ["factors_used", "factors_missing", "index", "risk"])
    n = 0
    with open(a.input, newline="", encoding="utf-8") as f:
        for i, row in enumerate(csv.DictReader(f), start=1):
            values = {}
            for fac in table.factors:
                raw = row.get(fac)
                if raw is None and fac in aliases:
                    raw = row.get(aliases[fac])
                values[fac] = _float(raw)
            scores = table.score_all(values)
            c = scoring.combine(scores, a.method, weights, table.factors if a.require_all else None)
            w.writerow([row.get(a.id_column, i)] + ["" if scores[k] is None else scores[k] for k in table.factors]
                       + [" ".join(c.used), " ".join(c.missing), "" if c.index is None else round(c.index, 3),
                          scoring.classify(c.index, *thresholds) if thresholds else ""])
            n += 1
    if a.output:
        out.close()
        print(f"{n} rows written to {a.output}", file=sys.stderr)


def _score_args(p, table_required: bool) -> None:
    p.add_argument("-o", "--output", help="output CSV (default: standard output)")
    p.add_argument("--table", required=table_required,
                   help="scoring table CSV: factor, range_min, range_max, score[, unit]" + ("" if table_required else " (default: the built-in white mold table)"))
    p.add_argument("--method", choices=["sum", "mean"], default="sum", help="combine the available scores by sum (default) or mean")
    p.add_argument("--weights", help="optional CSV with columns factor, weight (factors not listed count with weight 1)")
    p.add_argument("--require-all", action="store_true", help="no index unless every factor of the table has a score")
    p.add_argument("--thresholds", help="LOW,HIGH: risk classes low (< LOW), moderate, high (> HIGH); none by default")
    p.add_argument("--id-column", default="week_start", help="column identifying each row (default week_start)")
    p.set_defaults(func=cmd_score)


def main(argv: Optional[list] = None) -> None:
    p = argparse.ArgumentParser(prog="acree-disease", description="Cercospora leaf spot and white mold risk from sensor data.")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("cercospora", help="daily Cercospora infection values from humidity/temperature readings")
    c.add_argument("input", help="CSV with a timestamp, relative humidity (%%) and air temperature column")
    c.add_argument("-o", "--output", help="output CSV (default: standard output)")
    c.add_argument("--threshold", type=float, default=cercospora.DEFAULT_THRESHOLD, help="humid when RH is above this (default 80)")
    c.add_argument("--timezone", default=cercospora.DEFAULT_TIMEZONE, help="local time zone of the days (default America/Denver)")
    c.add_argument("--from", dest="date_from", help="first day (YYYY-MM-DD); default: first day with readings")
    c.add_argument("--to", dest="date_to", help="last day (YYYY-MM-DD); default: last day with readings")
    c.add_argument("--timestamp-column", default="timestamp")
    c.add_argument("--rh-column", default="relative_humidity")
    c.add_argument("--temp-column", default="temperature_f")
    c.add_argument("--temp-unit", choices=["F", "C"], default="F", help="unit of the temperature column (default F)")
    c.add_argument("--table", help="infection table CSV to use instead of the built-in one")
    c.set_defaults(func=cmd_cercospora)

    m = sub.add_parser("white-mold", help="white mold factor scores and a combined index from any subset of the factors")
    m.add_argument("input", help="CSV: week_start plus any of rainfall_in, mean_temp_f, mean_rh, irrigation_in, rotation_years "
                                 "(or the factor names WEEK_RF, WEEK_TEMP, WEEK_RH, WEEK_IRRIGATION, ROTATION)")
    _score_args(m, table_required=False)

    g = sub.add_parser("score", help="generic factor scoring with your own table (columns named after its factors)")
    g.add_argument("input", help="CSV with an id column and one column per factor of the table")
    _score_args(g, table_required=True)

    a = p.parse_args(argv)
    a.func(a)


if __name__ == "__main__":
    main()
