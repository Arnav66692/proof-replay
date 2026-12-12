"""Small, offline checks. No real training or test data required."""

import tempfile
import unittest
from pathlib import Path

import numpy as np

import gate


class DigitGate(unittest.TestCase):
    def test_wrong_archive_denied(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = Path(tmp) / "fake.zip"
            fake.write_bytes(b"Not UCI")
            with self.assertRaisesRegex(ValueError, "Archive mismatch"):
                gate.dataset(fake, "tra")

    def test_pixel_validation(self):
        row = b"1," * 64 + b"3"
        x, y = gate.read_csv(row)
        self.assertEqual(x.shape, (1, 64))
        self.assertEqual(y[0], 3)
        for bad in (
            b"1,2,3",
            b"-1," + row[2:],
            b"NaN," + row[2:],
            b"17," + row[2:],
            row[:-1] + b"10",
            row[:-1] + b"0.4",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                gate.read_csv(bad)

    def test_exact_tie_keeps_first(self):
        train = np.array([[0, 0], [1, 1], [0, 2]])
        labels = np.array([4, 2, 2])
        query = np.array([[0, 1], [1, 2], [0, 0]])
        predictions, tied, conflicts = gate.nearest(train, labels, query)
        np.testing.assert_array_equal(predictions, [4, 2, 4])
        self.assertEqual((tied, conflicts), (2, 1))

    def test_paired_losses_counted(self):
        labels = np.array([1, 2, 3, 4, 5])
        before = np.array([1, 2, 0, 0, 0])
        after = np.array([1, 0, 3, 4, 0])
        result = gate.counts(labels, before, after)
        self.assertEqual(result["fixed"], 2)
        self.assertEqual(result["regressed"], 1)
        self.assertEqual(result["both_correct"], 1)
        self.assertEqual(result["both_wrong"], 1)
        self.assertFalse(result["beats_published_and_rerun"])

    def test_equal_to_threshold_is_not_a_win(self):
        gold = np.zeros(100, dtype=int)
        before, after = gold.copy(), gold.copy()
        before[:4], after[:2] = 1, 1
        self.assertFalse(gate.counts(gold, before, after)["beats_published_and_rerun"])
        after[1] = 0
        self.assertTrue(gate.counts(gold, before, after)["beats_published_and_rerun"])
        self.assertFalse(gate.counts(gold, gold, gold)["beats_published_and_rerun"])

    def test_translations_preserve_sample_order(self):
        x = np.zeros((2, 64))
        x[0, 19], x[1, 27] = 16, 8
        aug = gate.augment(x, "shifted")
        self.assertEqual(aug.shape, (10, 64))
        np.testing.assert_allclose(aug[:2], x / 16)
        np.testing.assert_allclose(aug.sum(axis=1), np.tile([1, 0.5], 5))

    def test_small_custom_run(self):
        x = np.eye(64)[[9, 11, 13, 15, 19, 23, 26, 30, 32, 35]] * 16
        y = np.arange(10)
        result = gate.compare((x, y), (x, y))
        self.assertEqual(result["candidate_correct"], 10)
        self.assertFalse(result["beats_published_and_rerun"])
        with self.assertRaisesRegex(ValueError, "ten digits"):
            gate.compare((x[:-1], y[:-1]), (x, y))


if __name__ == "__main__":
    unittest.main()
