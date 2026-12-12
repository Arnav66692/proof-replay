"""Offline tests. Fixtures are invented byte strings, never real model data."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import benchmark
import bundle
import digits

HERE = Path(__file__).resolve().parent
PARTS = (b"model-v1", b"delta-A", b"delta-B")
BASE, A, B = PARTS
PATCHES = [(bundle.fingerprint(PARTS[:i]), PARTS[i]) for i in (1, 2)]


def approval(parts, **changes):
    return {"id": "fixture", "approved": True, "stack": bundle.fingerprint(parts),
            "metrics": {"passed": 1}, **changes}


class StoreTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix=".test-", dir=Path.cwd())
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.store = self.root / "store"
        self.first = bundle.pack(self.store, BASE, [], approval([BASE]))
        bundle.activate(self.store, self.first)
        self.next = bundle.pack(self.store, BASE, PATCHES, approval(PARTS))

    def active(self, key, parts):
        self.assertEqual(bundle.head(self.store), key)
        meta, data = bundle.load(self.store)
        self.assertEqual(data, tuple(parts))
        self.assertEqual(meta["evaluation"]["stack"], bundle.fingerprint(parts))

    def test_staging_legal_update_rollback_and_retry(self):
        self.active(self.first, [BASE])
        with self.assertRaisesRegex(ValueError, "no previous"):
            bundle.rollback(self.store, self.first)
        for _ in range(2):
            bundle.activate(self.store, self.next)
            self.active(self.next, PARTS)
        self.assertEqual(bundle.load(self.store)[0]["previous"], self.first)
        for _ in range(2):
            bundle.rollback(self.store, self.next)
            self.active(self.first, [BASE])

    def test_reject_bad_orders_and_missing_dependency_even_with_matching_evaluation(self):
        for patches in (PATCHES[::-1], PATCHES[1:], PATCHES[:1] * 2):
            parts = [BASE] + [raw for _, raw in patches]
            with self.subTest(parts=parts), self.assertRaisesRegex(ValueError, "parent"):
                bundle.pack(self.store, BASE, patches, approval(parts))
            self.active(self.first, [BASE])

    def test_deny_stale_or_incomplete_evaluation(self):
        for change in ({"stack": bundle.fingerprint([BASE])}, {"id": " "},
                       {"approved": False}, {"approved": 1}, {"approved": "true"},
                       {"metrics": None}, {"metrics": {"loss": float("nan")}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                bundle.pack(self.store, BASE, PATCHES, approval(PARTS, **change))
            self.active(self.first, [BASE])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            bundle.parse(b'{"approved": false, "approved": true}')

    def test_old_receipt_cannot_cover_changed_patch(self):
        changed = [PATCHES[0], (PATCHES[1][0], b"new delta")]
        with self.assertRaisesRegex(ValueError, "evaluation"):
            bundle.pack(self.store, BASE, changed, approval(PARTS))
        self.active(self.first, [BASE])

    def test_stale_candidate_and_wrong_rollback_source(self):
        alt = bundle.pack(self.store, A, [], approval([A]))
        bundle.activate(self.store, self.next)
        with self.assertRaisesRegex(ValueError, "stale"):
            bundle.activate(self.store, alt)
        with self.assertRaisesRegex(ValueError, "unexpected"):
            bundle.rollback(self.store, alt)
        self.active(self.next, PARTS)

    def test_damaged_staged_or_active_release(self):
        path = self.store / "releases" / self.next
        old = path.read_bytes()
        path.write_bytes(old[:-1])
        with self.assertRaisesRegex(ValueError, "integrity"):
            bundle.activate(self.store, self.next)
        self.active(self.first, [BASE])
        path.write_bytes(old)
        bundle.activate(self.store, self.next)
        path.write_bytes(old.replace(b"fixture", b"changed"))
        with self.assertRaisesRegex(ValueError, "integrity"):
            bundle.load(self.store)
        path.unlink()
        with self.assertRaises(FileNotFoundError):
            bundle.load(self.store)

    def test_missing_fallback_blocks_rollback(self):
        bundle.activate(self.store, self.next)
        (self.store / "releases" / self.first).unlink()
        with self.assertRaises(FileNotFoundError):
            bundle.rollback(self.store, self.next)
        self.active(self.next, PARTS)

    def test_malformed_pointer_fails_closed(self):
        for pointer in (b"", b"../bad\n", self.first.encode(), b"Z" * 64 + b"\n"):
            (self.store / "HEAD").write_bytes(pointer)
            with self.assertRaises(ValueError):
                bundle.load(self.store)
            with self.assertRaises(ValueError):
                bundle.activate(self.store, self.next)

    def test_rename_error_leaves_previous_state(self):
        with patch.object(os, "replace", side_effect=OSError("injected write failure")):
            with self.assertRaisesRegex(OSError, "injected"):
                bundle.activate(self.store, self.next)
        self.active(self.first, [BASE])

    def test_read_snapshot_survives_pointer_change(self):
        real_head = bundle.head

        def switch_after_snapshot(store):
            captured = real_head(store)
            bundle.publish(store / "HEAD", (self.next + "\n").encode())
            return captured

        with patch.object(bundle, "head", side_effect=switch_after_snapshot) as reader:
            self.assertEqual(bundle.load(self.store)[1], (BASE,))
            reader.assert_called_once()
        self.active(self.next, PARTS)

    def test_crash_before_and_after_swap_then_retry(self):
        for cut in ("before", "middle", "after"):
            with self.subTest(cut=cut):
                benchmark.run_child("bundle", self.store, "install", self.next, cut)
                if cut == "after":
                    self.active(self.next, PARTS)
                else:
                    self.active(self.first, [BASE])
                bundle.activate(self.store, self.next)
                self.active(self.next, PARTS)
                bundle.rollback(self.store, self.next)

    def test_post_commit_retry_does_not_roll_back_twice(self):
        bundle.activate(self.store, self.next)
        third = bundle.pack(self.store, B, [], approval([B]))
        bundle.activate(self.store, third)
        benchmark.run_child("bundle", self.store, "remove_A_first", third, "after")
        self.active(self.next, PARTS)
        bundle.rollback(self.store, third)
        self.active(self.next, PARTS)

    def cli(self, *args, ok=True):
        result = subprocess.run([sys.executable, "-B", HERE / "bundle.py", *args],
                                text=True, capture_output=True, timeout=10)
        if ok:
            self.assertEqual(result.returncode, 0, result.stderr)
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
        return result.stdout.strip()

    def test_own_files_cli(self):
        paths = [self.root / name for name in ("base file", "a", "b")]
        for path, data in zip(paths, PARTS):
            path.write_bytes(data)
        parent_a = self.cli("fingerprint", paths[0])
        parent_b = self.cli("fingerprint", *paths[:2])
        whole = self.cli("fingerprint", *paths)
        receipt = self.root / "evaluation.json"
        receipt.write_bytes(bundle.encode(approval(PARTS, stack=whole)))
        args = ("pack", self.store, paths[0], receipt, "--patch", parent_a, paths[1],
                "--patch", parent_b, paths[2])
        key = self.cli(*args)
        self.assertEqual(key, self.next)
        self.assertEqual(json.loads(self.cli("show", self.store, key))["previous"], self.first)
        self.cli("activate", self.store, key)
        self.assertEqual(json.loads(self.cli("show", self.store))["release"], key)
        self.assertEqual(bundle.digest(self.cli("read", self.store).encode()), key)
        self.cli("rollback", self.store, key)
        receipt.write_bytes(bundle.encode(approval(PARTS, approved=False)))
        self.cli(*args, ok=False)
        self.active(self.first, [BASE])


class BenchmarkTest(unittest.TestCase):
    def test_label_flips_and_tie_rule(self):
        self.assertEqual(benchmark.paired([0, 0, 1], [1, 1, 0], [1, 0, 2]),
                         {"changed": 3, "lost": 1, "gained": 1})
        self.assertEqual(digits.predict([bundle.encode([[0] * 65] * 10)], [[1] * 64]), [0])

    def test_failed_read_is_preserved_and_retry_still_runs(self):
        failures = []
        observations = [FileNotFoundError(), (benchmark.FULL, benchmark.FULL)]
        with tempfile.TemporaryDirectory(prefix=".test-", dir=Path.cwd()) as work:
            with patch.object(benchmark, "observe", side_effect=observations):
                outcome = benchmark.trial(
                    "bundle", Path(work), "install", "middle", PARTS,
                    {benchmark.BASE: approval([BASE]), benchmark.FULL: approval(PARTS)},
                    benchmark.observe, failures,
                )
        self.assertEqual(outcome, (None, None, True))
        self.assertIn("read failed (FileNotFoundError)", failures[0])

    def test_failed_writer_is_not_an_observed_outage(self):
        with tempfile.TemporaryDirectory(prefix=".test-", dir=Path.cwd()) as work:
            with patch.object(benchmark, "prepare", side_effect=OSError()):
                report, predictions, failures = benchmark.replay(Path(work), PARTS, {}, [])
        self.assertFalse(predictions)
        self.assertTrue(failures)
        for method in report.values():
            self.assertEqual(method["incomplete_interruptions"], 9)
            self.assertEqual(method["interrupted"], 0)
            self.assertEqual(method["unavailable"], 0)

    @unittest.skipUnless(shutil.which("node"), "Node is required for cross-runtime checks")
    def test_readable_unknown_state_is_denied_by_strict_reader(self):
        with tempfile.TemporaryDirectory(prefix=".test-", dir=Path.cwd()) as work:
            store = Path(work)
            base = bundle.encode([[0] * 65] * 10)
            (store / "base").write_bytes(base)
            seen, strict = benchmark.observe("loose", store, [[0] * 64], {}, set(), {})
        self.assertEqual(seen, "unknown:" + bundle.fingerprint([base]))
        self.assertIsNone(strict)

    def test_wrong_archive(self):
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            digits.load(Path(__file__))

    @unittest.skipUnless(shutil.which("node"), "Node is required for cross-runtime checks")
    def test_both_readers_reject_hash_valid_but_unapproved_release(self):
        with tempfile.TemporaryDirectory(prefix=".test-", dir=Path.cwd()) as work:
            store = Path(work)
            base = bundle.encode([[0] * 65] * 10)
            key = bundle.pack(store, base, [], approval([base]))
            release, _ = bundle.read(store, key)
            release["evaluation"]["approved"] = False
            data = bundle.encode(release)
            bad_key = bundle.digest(data)
            (store / "releases" / bad_key).write_bytes(data)
            (store / "HEAD").write_text(bad_key + "\n")
            with self.assertRaisesRegex(ValueError, "denied"):
                bundle.load(store)
            result = subprocess.run(["node", benchmark.NODE, "bundle", store],
                                    input=b"[]", capture_output=True, timeout=10)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"approval", result.stderr)
            self.assertFalse(result.stdout)


if __name__ == "__main__":
    unittest.main()
