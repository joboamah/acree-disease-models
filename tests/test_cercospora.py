"""Cercospora model tests (ported one-for-one from the platform's TypeScript tests, plus table and CLI checks)."""
import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone

from acree_disease import cercospora as cls
from acree_disease._util import php_round
from acree_disease.cli import main

D = date.fromisoformat


def day(h, t=70):
    """24 hour values: h is a number for the whole day or a list of 24 humidities; missing hours (0) get t = 0."""
    hs = h if isinstance(h, list) else [h] * 24
    return [cls.HourValue(x, 0 if x == 0 else t) for x in hs]


# Lookup for the tests: 72 F for 10 h -> 3, 70 F for 24 h -> 7, 70 F for 12 h -> 2.
LOOKUP = {(72, 10): 3, (70, 24): 7, (70, 12): 2}


class PhpRound(unittest.TestCase):
    def test_half_away_from_zero_and_conversion_noise(self):
        self.assertEqual(php_round(2.5), 3)
        self.assertEqual(php_round(-2.5), -3)
        self.assertEqual(php_round(((22.5 - 32) * 5 / 9) * 9 / 5 + 32), 23)
        self.assertEqual(php_round(-0.4), 0)
        self.assertEqual(php_round(72.49999999999999), 73)


class FinalValues(unittest.TestCase):
    def test_fills_gaps_up_to_five_hours(self):
        h = [90] * 24
        h[9], h[10], h[11], h[12] = 60, 0, 0, 70
        f = cls.final_values({D("2026-07-01"): day(h), D("2026-06-30"): day(90), D("2026-07-02"): day(90)}, D("2026-07-01"))
        self.assertEqual([x.h for x in f][9:13], [60, 63, 67, 70])

    def test_six_missing_hours_in_a_row_is_bad_data_also_across_midnight(self):
        h = [90] * 24
        h[0] = h[1] = h[2] = 0
        prev = [90] * 24
        prev[21] = prev[22] = prev[23] = 0
        s = {D("2026-07-01"): day(h), D("2026-06-30"): day(prev), D("2026-07-02"): day(90)}
        self.assertIsNone(cls.final_values(s, D("2026-07-01")))
        prev[21] = 90
        s[D("2026-06-30")] = day(prev)
        self.assertEqual(len(cls.final_values(s, D("2026-07-01"))), 24)

    def test_fills_a_gap_at_midnight_from_the_previous_evening(self):
        h = [80] * 24
        h[0] = h[1] = 0
        f = cls.final_values({D("2026-07-01"): day(h), D("2026-06-30"): day(50), D("2026-07-02"): day(80)}, D("2026-07-01"))
        self.assertEqual([x.h for x in f][:3], [60, 70, 80])

    def test_keeps_the_quirk_left_neighbour_at_window_start_counts_as_missing(self):
        prev = [0] * 24
        prev[19] = 50
        h = [80] * 24
        h[0] = 0
        self.assertIsNone(cls.final_values({D("2026-07-01"): day(h), D("2026-06-30"): day(prev), D("2026-07-02"): day(80)}, D("2026-07-01")))


class DailyAndCompute(unittest.TestCase):
    def test_hours_strictly_above_threshold_and_lookup(self):
        f = day([85] * 10 + [50] * 14, 72)
        self.assertEqual(cls.daily_value(f, LOOKUP, 80), (3, 10, 72))
        self.assertEqual(cls.daily_value(day(80), LOOKUP, 80)[0], 0)        # 80 is not above 80
        self.assertIsNone(cls.daily_value(day(90, 99), LOOKUP, 80)[0])      # not in the table
        self.assertEqual(cls.daily_value(None, LOOKUP, 80)[0], 0)           # bad data

    def test_two_day_value_is_the_sum_of_the_two_previous_days(self):
        s = {D(x): day(90) for x in ("2026-06-29", "2026-06-30", "2026-07-01", "2026-07-02")}
        rows = cls.compute(s, D("2026-06-30"), D("2026-07-01"), 80, LOOKUP)
        self.assertEqual([(r.day.isoformat(), r.infection_value, r.two_day_value) for r in rows],
                         [("2026-06-30", 7, 0), ("2026-07-01", 7, 7)])
        self.assertEqual(cls.compute(s, D("2026-06-29"), D("2026-07-02"), 80, LOOKUP)[-1].two_day_value, 14)

    def test_a_day_without_data_is_bad_data(self):
        r = cls.compute({}, D("2026-07-01"), D("2026-07-01"), 80, LOOKUP)[0]
        self.assertEqual((r.infection_value, r.two_day_value, r.invalid_hours), (0, 0, 24))
        self.assertEqual(r.risk, "bad_data")


class Risk(unittest.TestCase):
    def test_classes_on_the_two_day_value(self):
        mk = lambda v: cls.CercosporaDay(D("2026-07-01"), 1, v, 0, 0, None)
        self.assertEqual([cls.risk(mk(v)) for v in (3, 4, 6, 7)], ["low", "moderate", "moderate", "high"])
        self.assertEqual(cls.risk(cls.CercosporaDay(D("2026-07-01"), None, None, 0, 0, None)), "missing")


class Table(unittest.TestCase):
    def test_packaged_table_is_complete(self):
        t = cls.load_infection_table()
        self.assertEqual(len(t), 51 * 24)   # 55-105 F x 1-24 h
        self.assertEqual(min(k[0] for k in t), 55)
        self.assertEqual(max(k[0] for k in t), 105)
        self.assertTrue(all(0 <= v <= 7 for v in t.values()))


class HourlyMeansAndCli(unittest.TestCase):
    def test_hourly_means_round_per_local_hour(self):
        utc = timezone.utc
        r = [(datetime(2026, 7, 1, 18, 5, tzinfo=utc), 80.0, 70.0), (datetime(2026, 7, 1, 18, 35, tzinfo=utc), 81.0, 71.0)]
        h = cls.hourly_means(r, "America/Denver")   # 18:xx UTC = 12:xx MDT
        self.assertEqual(h[D("2026-07-01")][12], cls.HourValue(81, 71))   # 80.5 -> 81, 70.5 -> 71 (half away from zero)
        self.assertEqual(h[D("2026-07-01")][11], cls.MISSING)

    def test_cli_end_to_end(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "r.csv")
            with open(src, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["timestamp", "relative_humidity", "temperature_f"])
                for day_ in (29, 30):
                    for hour in range(24):
                        w.writerow([f"2026-06-{day_:02d}T{hour:02d}:30:00-06:00", 92 if hour < 12 else 60, 70])
                for hour in range(24):
                    w.writerow([f"2026-07-01T{hour:02d}:30:00-06:00", 92 if hour < 12 else 60, 70])
            buf = io.StringIO()
            with redirect_stdout(buf):
                main(["cercospora", src, "--from", "2026-06-30", "--to", "2026-07-01"])
            rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
            self.assertEqual([r["date"] for r in rows], ["2026-06-30", "2026-07-01"])
            # 12 humid hours at 70 F each day -> the table's value for (70 F, 12 h). Days before --from count as 0, so
            # the first day's two-day value is 0 and the second day's is the first day's value.
            t = cls.load_infection_table()
            self.assertEqual(int(rows[0]["infection_value"]), t[(70, 12)])
            self.assertEqual(int(rows[0]["two_day_value"]), 0)
            self.assertEqual(int(rows[1]["two_day_value"]), t[(70, 12)])


if __name__ == "__main__":
    unittest.main()
