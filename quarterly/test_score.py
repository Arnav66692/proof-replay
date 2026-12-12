"""Tiny fixtures for the matched scorer. No benchmark downloads needed."""

import csv
import tempfile
import unittest
from pathlib import Path

import numpy as np

import score


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "input.csv"

    def write(self, *rows):
        with self.path.open("w", newline="") as stream:
            csv.writer(stream).writerows(rows)
        return self.path

    def test_candidate_sorted_by_identifier(self):
        header = ["id", *(f"h{i}" for i in range(1, 9))]
        x = score.read_values(
            self.write(header, ["Q2", *[3] * 8], ["Q1", *[4] * 8]),
            "candidate",
            ("Q1", "Q2"),
        )
        np.testing.assert_array_equal(x[:, 0], [4, 3])

    def test_invalid_candidate(self):
        header = ["id", *(f"h{i}" for i in range(1, 9))]
        row = ["Q1", *[3] * 8]
        for records in (
            [],
            [row, row],
            [row[:-1]],
            [[*row, ""]],
            [["Q2", *row[1:]]],
            [[*row[:-1], "nan"]],
            [[*row[:-1], "inf"]],
            [[*row[:-1], ""]],
        ):
            with self.subTest(records=records), self.assertRaises(ValueError):
                score.read_values(self.write(header, *records), "candidate", ("Q1",))

    def test_archive_filter_and_padding(self):
        header = ["id", *(f"F{i}" for i in range(1, 49))]
        row = ["Q1", *range(8), *[""] * 40]
        x = score.read_values(self.write(header, ["Y1"], row), "archive", ("Q1",))
        np.testing.assert_array_equal(x, [range(8)])
        row[-1] = 7
        with self.assertRaises(ValueError):
            score.read_values(self.write(header, row), "archive", ("Q1",))

    def test_alternate_archive_header(self):
        header = ["id", *(f"X{i}" for i in range(1, 49))]
        row = ["Q1", *range(8), *["NA"] * 40]
        x = score.read_values(self.write(header, row), "archive", ("Q1",))
        np.testing.assert_array_equal(x, [range(8)])
        header[4] = "F4"
        with self.assertRaises(ValueError):
            score.read_values(self.write(header, row), "archive", ("Q1",))

    def test_metadata(self):
        header = ["M4id", "category", "Frequency", "Horizon", "SP"]
        row = ["Q1", "Finance", 4, 8, "Quarterly"]
        self.assertTrue(score.finance_mask(self.write(header, row), ("Q1",), 1)[0])
        for records in ([row, row], [[*row[:3], 9, "Quarterly"]], []):
            with self.subTest(records=records), self.assertRaises(ValueError):
                score.finance_mask(self.write(header, *records), ("Q1",), 1)

    def test_training_scale(self):
        header = [f"V{i}" for i in range(1, 9)]
        row = ["Q1", 1, 2, 3, 4, 3, 6, ""]
        scale = score.read_values(self.write(header, row), "train", ("Q1",))
        self.assertEqual(scale[0], 3)
        row[2] = ""
        with self.assertRaises(ValueError):
            score.read_values(self.write(header, row), "train", ("Q1",))
        with self.assertRaises(ValueError):
            score.read_values(self.write(header, ["Q1", *[1] * 7]), "train", ("Q1",))


class ScoringTests(unittest.TestCase):
    def test_hand_calculation(self):
        actual = np.array([[2.0, -3.0] * 4])
        forecast = np.array([[6.0, -3.0] * 4])
        np.testing.assert_allclose(
            score.losses(actual, forecast, np.array([4])), [[50, 0.5]]
        )

    def test_undefined_scores_fail(self):
        x = np.zeros((1, 8))
        with self.assertRaises(ValueError):
            score.losses(x, x, np.ones(1))
        with self.assertRaises(ValueError):
            score.owa(np.array([[0, 1], [1, 1]]))

    def test_paired_interval_vs_explicit_resampling(self):
        rng = np.random.default_rng(99)
        errors = rng.uniform(1, 3, size=(7, 8, 2))
        bounds = score.intervals(errors, draws=101)
        samples = np.random.default_rng(412).integers(7, size=(101, 7))
        totals = errors[samples].sum(axis=1)
        ratios = (totals / totals[:, :1, :]).mean(axis=-1)
        gaps = ratios[:, -1:] - ratios[:, :-1]
        np.testing.assert_allclose(bounds, np.percentile(gaps, [2.5, 97.5], axis=0).T)

    def test_ratio_of_means_and_strict_gate(self):
        errors = np.ones((3, len(score.MODELS), 2))
        errors[:, 0, :] = [[1, 4], [2, 2], [3, 1]]
        errors[:, -1, :] = [[2, 1], [2, 1], [1, 1]]
        report = score.summarize(errors)
        self.assertEqual(report["targets"], 24)
        self.assertAlmostEqual(
            report["metrics"]["candidate"]["owa"], (5 / 6 + 3 / 7) / 2
        )
        comparison = report["comparisons"]["Naive2"]
        for key in ("smape_wins", "smape_losses", "smape_ties"):
            self.assertEqual(comparison[key], 1)
        self.assertFalse(report["passed"])  # Better than Naive2, worse than Theta
        errors[:, 1] = errors[:, -1]
        self.assertFalse(score.summarize(errors)["passed"])  # Equal to Theta
        errors[:, 1] *= 2
        self.assertTrue(score.summarize(errors)["passed"])


if __name__ == "__main__":
    unittest.main()
