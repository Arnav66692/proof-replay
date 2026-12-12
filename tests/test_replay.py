import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/replay-claim/scripts"))
import replay


def panel(n, base="0.97", new="0.98"):
    return {str(i): (str(i), replay.number(base), replay.number(new)) for i in range(n)}


class ReplayTest(unittest.TestCase):
    def test_tie_at_decimal_gate(self):
        x = panel(12)
        result = replay.compare(replay.plan(x, "accuracy", "higher", "0.01"), x)
        self.assertEqual(result["gain"], 0.01)
        self.assertEqual(result["verdict"], "below_gate")
        self.assertEqual(result["single_group_reversals"], 0)

    def test_win(self):
        x = panel(12)
        p = replay.plan(x, "accuracy", "higher", "0.009")
        self.assertEqual(replay.compare(p, x)["verdict"], "supported")
        self.assertEqual(
            replay.compare(p, x), replay.compare(p, dict(reversed(x.items())))
        )

    def test_weighting_and_single_group(self):
        x = panel(2, "10", "9")
        x["c"] = ("1", replay.number("0"), replay.number("8"))
        p = replay.plan(x, "error", "lower", "0")
        self.assertEqual(replay.compare(p, x)["gain"], -2)
        x.pop("c")
        x["1"] = x["0"]
        y = replay.compare(replay.plan(x, "error", "lower", 0), x)
        self.assertIsNone(y["gain_interval_95"])
        self.assertEqual(y["verdict"], "uncertain")

    def test_example(self):
        p = json.loads((ROOT / "examples/plan.json").read_text())
        x, _ = replay.read_table(ROOT / "examples/pairs.csv", True)
        self.assertEqual(replay.compare(p, x, True)["reversing_groups"], ["north"])
        self.assertNotIn("reversing_groups", replay.compare(p, x))
        with contextlib.redirect_stdout(io.StringIO()):
            code = replay.main(
                [
                    "check",
                    str(ROOT / "examples/plan.json"),
                    str(ROOT / "examples/pairs.csv"),
                    "--require-gain",
                ]
            )
        self.assertEqual(code, 1)

    def test_membership(self):
        x = panel(5)
        p = replay.plan(x, "accuracy", "higher", 0)
        for bad in (panel(4), panel(6), {**x, "2": x["3"]}):
            with self.assertRaises(ValueError):
                replay.compare(p, bad)

    def test_invalid_csv(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "data"
            for data in (
                "a,x,1,2\na,x,1,2",
                "a,x,1,nan",
                ",x,1,2",
                "a, y,1,2",
                "a,y,1",
                "a,y,1,inf",
                "a,y,1,1e99999",
            ):
                path.write_text("id,group,baseline,candidate\n" + data + "\n")
                with self.assertRaises(ValueError):
                    replay.read_table(path, True)

    def test_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "plan"
            argv = [
                "freeze",
                str(ROOT / "examples/cohort.csv"),
                str(path),
                "--metric",
                "MAE",
                "--direction",
                "lower",
            ]
            self.assertEqual(replay.main(argv), 0)
            self.assertEqual(
                path.read_bytes(), (ROOT / "examples/plan.json").read_bytes()
            )
            with (
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit) as err,
            ):
                replay.main(argv)
            self.assertEqual(err.exception.code, 2)
