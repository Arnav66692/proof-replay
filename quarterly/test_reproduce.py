import hashlib
import tempfile
import unittest
from pathlib import Path

from fetch import verify_blob
from reproduce import LOCKED, check_lock, match


class ReproduceTests(unittest.TestCase):
    def test_manifest_coverage_and_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in LOCKED:
                (folder / name).write_bytes(b"x")
            digest = hashlib.sha256(b"x").hexdigest()
            manifest = folder / "lock.sha256"
            good = "".join(f"{digest}  {name}\n" for name in sorted(LOCKED))
            missing = good.replace(f"{digest}  forecasts.csv\n", "")
            for bad in ("", missing, good + good, good + f"{digest}  extra\n"):
                manifest.write_text(bad)
                with self.assertRaises(ValueError):
                    check_lock(folder)
            manifest.write_text(good)
            check_lock(folder)
            (folder / "forecasts.csv").write_bytes(b"y")
            with self.assertRaisesRegex(ValueError, "forecasts.csv differs"):
                check_lock(folder)

    def test_archive_hash(self):
        verify_blob(b"", "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        with self.assertRaises(ValueError):
            verify_blob(b"changed", "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")

    def test_compare_reports(self):
        match({"metric": [1.0 + 1e-12]}, {"metric": [1.0]})
        for bad in ({}, {"metric": []}, {"metric": [1.01]}):
            with self.assertRaises(ValueError):
                match(bad, {"metric": [1.0]})
