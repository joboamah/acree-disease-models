"""Writes synthetic example inputs (not real sensor data): 15-minute humidity/temperature readings for July 1-14,
2026 with humid nights, a rainy spell and a few gaps, and six weeks of white mold inputs (one with only two factors)."""
import csv
import math
import random
from datetime import datetime, timedelta, timezone

random.seed(7)
start = datetime(2026, 6, 30, 6, 0, tzinfo=timezone.utc)   # June 30 00:00 MDT: the day before the first day
with open("sample_readings.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["timestamp", "relative_humidity", "temperature_f"])
    t = start
    while t < start + timedelta(days=16):
        local_h = (t - timedelta(hours=6)).hour + (t.minute / 60)
        day = (t - start).days
        temp = 72 + 12 * math.sin((local_h - 9) / 24 * 2 * math.pi) + random.gauss(0, 1)
        rh = 70 - 22 * math.sin((local_h - 9) / 24 * 2 * math.pi) + (12 if 5 <= day <= 7 else 0) + random.gauss(0, 3)
        gap = (day == 9 and 2 <= local_h < 5) or (day == 11 and 0 <= local_h < 7)   # a short gap and a long one
        if not gap:
            w.writerow([t.isoformat().replace("+00:00", "Z"), round(min(rh, 100), 1), round(temp, 1)])
        t += timedelta(minutes=15)

with open("sample_weeks.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["week_start", "rainfall_in", "mean_temp_f", "mean_rh", "irrigation_in", "rotation_years"])
    for i, row in enumerate([(0.05, 66.2, 48.0, 1.2, 4), (0.42, 71.5, 62.3, 1.6, 4), (1.30, 74.8, 79.1, 2.0, 1),
                             (0.75, 79.0, 70.4, 2.4, 1), (0.00, 84.3, 41.2, 1.5, 1)]):
        w.writerow([(datetime(2026, 7, 6) + timedelta(weeks=i)).date().isoformat(), *row])
    w.writerow(["2026-08-10", 0.30, 77.5, "", "", ""])   # a week with only rainfall and temperature
