"""Synthetic cutoff contracts. No network or benchmark inputs required."""
import json
import subprocess
import sys
import unittest
from dataclasses import replace
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from audit import Forecast, Source, check, score, timestamp

ROOT = Path(__file__).resolve().parent
NOW = timestamp("2025-01-01T09:00:00Z")
STEP = timedelta(seconds=1)
TICK = timedelta(microseconds=1)
BASE = Source("base", "A", NOW - STEP, NOW, 2)
CALL = Forecast("f", "A", NOW, NOW + STEP, 3, 2, ("base",))


class Cutoffs(unittest.TestCase):
    def test_custom_window_and_equal_values(self):
        older = replace(BASE, row_id="older", observed_at=NOW - 2 * STEP)
        request = replace(CALL, used_ids=("base", "older"))
        result = score(*check([older, BASE], [request], "mean2"))
        self.assertEqual(result["first_bad"]["reason"], "wrong_lag")
        self.assertEqual(result["first_bad"]["expected"]["id"], "older")
        self.assertEqual(result["original"], result["corrected"])
        for model in ("mean", "mean0", "mean-2", "mean2.5", "other"):
            with self.subTest(model=model), self.assertRaises(ValueError):
                check([older, BASE], [request], model)

    def test_vintage_switch_and_observation_order(self):
        new = Source("revision", "A", NOW - STEP, NOW + TICK, 5)
        older = Source("older", "A", NOW - 2 * STEP, NOW + 2 * TICK, 6)
        calls = [replace(CALL, forecast_id=str(i), cutoff=NOW + i * TICK, used_ids=(key,))
                 for i, key in enumerate(("revision", "revision", "base", "revision"))]
        _, results = check([BASE, new, older], calls[::-1])
        self.assertEqual([r.expected_ids for r in results],
                         [("base",), ("revision",), ("revision",), ("revision",)])
        self.assertEqual([r.issues for r in results],
                         [((0, "revision"),), (), ((0, "superseded"),), ()])

    def test_exact_lookup_and_age_are_inclusive(self):
        at = timestamp("2025-01-01T10:00:00+01:00")
        self.assertEqual(at, NOW)
        f = replace(CALL, as_of=at - STEP)
        for mode, age, request, reason in [
            ("asof", STEP, CALL, None),
            ("exact", STEP, f, None),
            ("exact", STEP, CALL, "no_match"),
            ("asof", STEP - TICK, f, "expired"),
            ("asof", STEP, replace(f, as_of=f.as_of - TICK), "after_as_of"),
        ]:
            with self.subTest(mode=mode, age=age, request=request):
                _, (item,) = check([BASE], [request], mode=mode, max_age=age)
                self.assertEqual(item.expected_ids, () if reason else ("base",))
                self.assertEqual(item.issues, ((0, reason),) if reason else ())

    def test_unknown_ids_and_missing_groups_are_excluded_from_both_scores(self):
        unknown = replace(CALL, forecast_id="missing", used_ids=("absent",), target_at=NOW + 2 * STEP)
        missing = replace(CALL, forecast_id="other", series="B")
        result = score(*check([BASE], [CALL, unknown, missing]))
        self.assertEqual(result["first_reason_counts"], {"wrong_series": 1, "unknown_id": 1})
        self.assertEqual((result["matched"], result["excluded"]), (1, 2))
        self.assertEqual(result["original"], result["corrected"])
        self.assertEqual(result["corrected"], {"n": 1, "mae": 1, "rmse": 1})
        empty = score(*check([BASE], [missing]))
        self.assertEqual(empty["status"], "DENY")
        self.assertIsNone(empty["original"])
        self.assertIsNone(empty["corrected"])

    def test_delayed_last_input_takes_priority_over_shifted_window(self):
        rows = [Source(str(i), "A", NOW - (22 - i) * STEP, NOW, i) for i in range(23)]
        rows[-1] = replace(rows[-1], available_at=NOW + TICK)
        f = replace(CALL, used_ids=tuple(str(i) for i in range(1, 23)), threshold=11.5)
        by_id, (item,) = check(rows, [f], "mean22")
        self.assertEqual(item.expected_ids, tuple(str(i) for i in range(22)))
        self.assertEqual(item.issues[0], (21, "late"))
        change = score(by_id, [item])["first_change"]
        self.assertEqual((change["used_id"], change["slot"]), ("22", 22))
        self.assertEqual((change["original"], change["corrected"]), (11.5, 10.5))
        self.assertEqual((change["review_before"], change["review_after"]), (True, False))

    def test_same_value_wrong_group_inside_window(self):
        rows = [Source(str(i), "A", NOW - (21 - i) * STEP, NOW, 2) for i in range(22)]
        ids = [row.row_id for row in rows]
        rows.append(replace(rows[6], row_id="foreign", series="B", available_at=NOW - STEP))
        ids[6] = "foreign"
        result = score(*check(rows, [replace(CALL, used_ids=tuple(ids))], "mean22"))
        self.assertEqual(result["first_bad"]["reason"], "wrong_series")
        self.assertEqual(result["first_bad"]["expected"]["id"], "6")
        self.assertEqual(result["original"], result["corrected"])

    def test_invalid_structure_is_rejected(self):
        for rows, calls in [
            ([BASE, BASE], [CALL]),
            ([BASE, replace(BASE, row_id="copy")], [CALL]),
            ([BASE, Source("old", "A", NOW - STEP, NOW - STEP, 1)], [CALL]),
            ([replace(BASE, available_at=NOW - 2 * STEP)], [CALL]),
            ([BASE], [CALL, replace(CALL, forecast_id="copy")]),
            ([BASE], [CALL, replace(CALL, target_at=NOW + 2 * STEP)]),
            ([BASE], [replace(CALL, target_at=NOW)]),
            ([BASE], [replace(CALL, as_of=NOW + TICK)]),
            ([BASE], [replace(CALL, used_ids=("base", "base"))]),
            ([replace(BASE, value=float("inf"))], [CALL]),
            ([replace(BASE, available_at=NOW.replace(tzinfo=None))], [CALL]),
            ([BASE], [replace(CALL, threshold=float("nan"))]),
            ([BASE], [replace(CALL, actual=float("-inf"))]),
        ]:
            with self.subTest(rows=rows, calls=calls), self.assertRaises(ValueError):
                check(rows, calls)


class CommandLine(unittest.TestCase):
    @staticmethod
    def invoke(*args):
        return subprocess.run([sys.executable, "-B", "audit.py", *args], cwd=ROOT,
                              text=True, capture_output=True, timeout=10)

    def test_clean_and_denied_examples(self):
        ok = self.invoke("examples/sources.csv", "examples/clean.csv")
        self.assertEqual(ok.returncode, 0, ok.stderr)
        self.assertEqual(json.loads(ok.stdout)["status"], "PASS")
        denied = self.invoke("examples/sources.csv", "examples/denied.csv", "--details")
        self.assertEqual(denied.returncode, 1, denied.stderr)
        report = json.loads(denied.stdout)
        self.assertEqual(report["status"], "DENY")
        self.assertEqual([v["reason"] for v in report["violations"]], ["late", "revision", "future"])
        self.assertEqual(report["first_bad"]["used_id"], "a1")
        self.assertEqual(report["first_bad"]["expected"]["id"], "a0")
        self.assertEqual(report["review_changes"], 3)
        self.assertAlmostEqual(report["original"]["mae"], 2 / 3)
        self.assertEqual(report["corrected"]["mae"], 3)
        short = self.invoke("examples/sources.csv", "examples/denied.csv", "--text")
        self.assertEqual(short.returncode, 1)
        for phrase in ("First bad source", "Used a1", "Expected a0", "review → skip"):
            self.assertIn(phrase, short.stdout)

    def test_bad_availability_fails_before_scoring(self):
        with TemporaryDirectory(dir=ROOT) as folder:
            path = Path(folder) / "sources.csv"
            data = (ROOT / "examples/sources.csv").read_text()
            for offset in ("", "-00:00", "+01:95", "+24:00", None):
                with self.subTest(offset=offset):
                    release = "2025-01-01T09:58:01"
                    value = release + offset if offset is not None else ""
                    path.write_text(data.replace(release + "Z", value))
                    result = self.invoke(path, "examples/clean.csv")
                    self.assertEqual(result.returncode, 2)
                    self.assertIn("line 2", result.stderr)
                    self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
