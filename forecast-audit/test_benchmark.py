"""Independent checks with synthetic histories. No download or external packages."""
import random
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import audit
import benchmark
import panel

START = datetime(2020, 1, 1, 20, tzinfo=timezone.utc)
DAY = timedelta(days=1)


class Benchmark(unittest.TestCase):
    def test_hash_pin_precedes_parsing(self):
        with TemporaryDirectory(dir=Path(__file__).parent) as folder:
            path = Path(folder) / "input.csv"
            path.write_bytes(b"untrusted data")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                panel.load(path)

    def test_all_models_use_only_history(self):
        dates = tuple(START + i * DAY for i in range(401))
        # A single impulse at the final historical date makes every forecast distinct.
        for target in (0.0, 100.0):
            values = (0.0,) * 399 + (22.0, target)
            result = panel.clean(panel.Panel(dates, {"A": values}))
            self.assertEqual(result["n"], 1)
            for model, prediction in (("persistence", 22), ("mean22", 1), ("ewma94", 1.32)):
                self.assertAlmostEqual(result["pooled"][model]["rmse"], abs(prediction - target))

    def test_schedule_and_export_roundtrip(self):
        dates = tuple(START + i * DAY for i in range(536))
        data = panel.Panel(dates, {"A": tuple(range(536))})
        rows, calls, labels = panel.replay(data, "mean22")
        for i, call in enumerate(calls):
            expected = {0: "future", 3: "late", 6: "revision"}.get(i % 10)
            self.assertEqual(labels[call.forecast_id], expected)
            self.assertEqual(call.threshold, 199.5)
        with TemporaryDirectory(dir=Path(__file__).parent) as folder:
            for name, items, kind in (("sources", rows, audit.Source), ("calls", calls, audit.Forecast)):
                path = Path(folder) / f"{name}.csv"
                benchmark.write_csv(path, items)
                self.assertEqual(audit.read_rows(path, kind), items)
                with self.assertRaises(FileExistsError):
                    benchmark.write_csv(path, items)
        by_id, checks = audit.check(rows, calls, "mean22")
        result = audit.score(by_id, checks)
        self.assertEqual(result["first_reason_counts"], {"future": 14, "late": 14, "revision": 13})
        self.assertEqual(result["matched"], 136)
        self.assertEqual(result["review_changes"], 0)
        # The reference must fail closed even if counts stay unchanged.
        checks[0] = replace(checks[0], expected_ids=checks[0].expected_ids[::-1])
        with self.assertRaisesRegex(ValueError, "verification failed"):
            benchmark.verify_history(rows, checks, labels, 22)

    def test_reference_agrees_on_releases_and_historical_requests(self):
        rng = random.Random(247)
        rows, calls = [], []
        for group in ("A", "B", "C"):
            for i in range(60):
                stamp = START + i * DAY
                for revision in range(1 + rng.randrange(3)):
                    release = stamp + (rng.randrange(3) + revision * 3) * DAY
                    rows.append(audit.Source(f"{group}-{i}-{revision}", group, stamp, release, i))
                at = stamp - rng.randrange(3) * DAY
                calls.append(audit.Forecast(f"{group}-{i}", group, stamp, stamp + DAY,
                                            0.0, 1.0, (f"{group}-{i}-0",), at))
        rows.sort(key=lambda r: r.available_at)
        rng.shuffle(calls)
        for mode in ("asof", "exact"):
            for model, width in panel.WINDOWS.items():
                forecasts = [replace(f, used_ids=f.used_ids * width) for f in calls]
                age = 27 * DAY if width > 1 else 3 * DAY
                _, results = audit.check(rows, forecasts, model, mode, age)
                for item in results:
                    visible = benchmark.reference(rows, item.forecast, mode, age)
                    expected = tuple(r.row_id for r in visible[-width:]) if len(visible) >= width else ()
                    self.assertEqual(item.expected_ids, expected)
                    self.assertEqual(bool(item.issues), item.forecast.used_ids != expected)


if __name__ == "__main__":
    unittest.main()
