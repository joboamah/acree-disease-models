"""White mold factor scoring and the generic scoring engine."""
import csv
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date, datetime, timezone

from acree_disease import scoring
from acree_disease import white_mold as wm
from acree_disease.cli import main


class Scores(unittest.TestCase):
    def test_table_has_five_factors(self):
        t = wm.load_factor_table()
        self.assertEqual(set(t.factors), set(wm.FACTORS))
        self.assertEqual(sum(len(v) for v in t.ranges.values()), 18)

    def test_scores_at_range_edges_and_gaps(self):
        self.assertEqual(wm.score("WEEK_RF", 0.0), 1)
        self.assertEqual(wm.score("WEEK_RF", 0.10), 1)
        self.assertEqual(wm.score("WEEK_RF", 0.105), 2)    # in the gap 0.10-0.11: scores with the next range up
        self.assertEqual(wm.score("WEEK_RF", 0.11), 2)
        self.assertEqual(wm.score("WEEK_RF", 1.5), 4)
        self.assertEqual(wm.score("WEEK_TEMP", 64.0), 1)
        self.assertEqual(wm.score("WEEK_TEMP", 64.05), 2)
        self.assertEqual(wm.score("WEEK_TEMP", 75), 3)
        self.assertEqual(wm.score("WEEK_RH", 80), 4)
        self.assertEqual(wm.score("WEEK_IRRIGATION", 2.0), 3)
        self.assertEqual(wm.score("ROTATION", 1), 2)       # host crop again within 2 years: higher risk
        self.assertEqual(wm.score("ROTATION", 4), 1)
        self.assertEqual(wm.score("ROTATION", 2.5), 1)     # between the ranges 0-2 and 3-10: scores like 3
        self.assertIsNone(wm.score("ROTATION", 11))        # above the last range
        self.assertIsNone(wm.score("WEEK_RF", -1))
        self.assertIsNone(wm.score("WEEK_RF", None))
        self.assertIsNone(wm.score("NOT_A_FACTOR", 1))


class Combine(unittest.TestCase):
    def test_all_five_factors_sum(self):
        s = wm.week_scores(wm.WeekInputs(date(2026, 7, 6), 0.6, 72, 80, 1.5, 1))
        self.assertEqual(s.scores, {"ROTATION": 2, "WEEK_IRRIGATION": 2, "WEEK_RF": 3, "WEEK_RH": 4, "WEEK_TEMP": 3})
        self.assertEqual(wm.weekly_index(s), 14)

    def test_subset_of_factors_is_enough(self):
        s = wm.week_scores(wm.WeekInputs(date(2026, 7, 6), rainfall_in=0.6, mean_temp_f=72))   # two factors only
        c = wm.combine_week(s)
        self.assertEqual((c.index, set(c.used)), (6, {"WEEK_RF", "WEEK_TEMP"}))
        self.assertEqual(set(c.missing), {"WEEK_RH", "WEEK_IRRIGATION", "ROTATION"})
        self.assertEqual(wm.weekly_index(s, method="mean"), 3.0)
        self.assertIsNone(wm.weekly_index(s, require_all=True))

    def test_weights_optional_and_partial(self):
        s = wm.week_scores(wm.WeekInputs(date(2026, 7, 6), 0.6, 72, 80, 1.5, 1))
        self.assertEqual(wm.weekly_index(s, {"WEEK_RH": 2}), 18)          # unlisted factors weigh 1
        self.assertAlmostEqual(wm.weekly_index(s, {"WEEK_RH": 2}, "mean"), 3.0)   # 18 / 6

    def test_no_scores_gives_no_index(self):
        self.assertIsNone(wm.weekly_index(wm.week_scores(wm.WeekInputs(date(2026, 7, 6)))))

    def test_risk_needs_thresholds_that_fit_the_index(self):
        self.assertEqual([wm.risk(v) for v in (24, 25, 35, 36, None)], ["low", "moderate", "moderate", "high", "missing"])
        self.assertEqual(scoring.classify(9, 8, 12), "moderate")

    def test_custom_table(self):
        t = scoring.ScoreTable([{"factor": "LEAF_WET_H", "range_min": "0", "range_max": "6", "score": "1"},
                                {"factor": "LEAF_WET_H", "range_min": "6.01", "range_max": "24", "score": "3"}])
        self.assertEqual(scoring.combine(t.score_all({"LEAF_WET_H": 10})).index, 3)

    def test_weekly_weather_means(self):
        utc = timezone.utc
        r = [(datetime(2026, 7, 6, 18, tzinfo=utc), 80, 70), (datetime(2026, 7, 8, 18, tzinfo=utc), 60, 80)]
        self.assertEqual(wm.weekly_weather(r), {date(2026, 7, 6): (75.0, 70.0, 2)})


class Cli(unittest.TestCase):
    def run_cli(self, args):
        buf = io.StringIO()
        with redirect_stdout(buf):
            main(args)
        return list(csv.DictReader(io.StringIO(buf.getvalue())))

    def test_white_mold_with_some_factors(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "w.csv")
            with open(src, "w", newline="") as f:
                f.write("week_start,rainfall_in,mean_temp_f\n2026-07-06,0.6,72\n")
            row = self.run_cli(["white-mold", src, "--thresholds", "4,8"])[0]
            self.assertEqual((row["score_WEEK_RF"], row["score_WEEK_TEMP"], row["score_ROTATION"]), ("3", "3", ""))
            self.assertEqual((row["index"], row["risk"]), ("6.0", "moderate"))
            self.assertEqual(row["factors_missing"], "ROTATION WEEK_IRRIGATION WEEK_RH")

    def test_generic_score_command_with_own_table(self):
        with tempfile.TemporaryDirectory() as d:
            tab, src = os.path.join(d, "t.csv"), os.path.join(d, "x.csv")
            with open(tab, "w", newline="") as f:
                f.write("factor,range_min,range_max,score\nA,0,5,1\nA,5.01,10,2\nB,0,1,4\n")
            with open(src, "w", newline="") as f:
                f.write("site,A,B\nnorth,7,0.5\nsouth,2,\n")
            rows = self.run_cli(["score", src, "--table", tab, "--id-column", "site", "--method", "mean"])
            self.assertEqual([(r["site"], r["index"], r["factors_missing"]) for r in rows], [("north", "3.0", ""), ("south", "1.0", "B")])


if __name__ == "__main__":
    unittest.main()
