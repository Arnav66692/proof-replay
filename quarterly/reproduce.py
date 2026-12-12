"""Verify the forecast lock and repeat the M4 comparison from source archives."""

import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
import tempfile
from pathlib import Path

from fetch import fetch
from score import MODELS, evaluate

ROOT = Path(__file__).resolve().parent


LOCKED = {
    "PLAN.md",
    "MODEL.md",
    "fit.py",
    "requirements.txt",
    "development.json",
    "forecasts.csv",
    "smape-plan.json",
}


def check_lock(root=ROOT):
    required = LOCKED.copy()
    for line in (root / "lock.sha256").read_text().splitlines():
        digest, name = line.split("  ", 1)
        if name not in required:
            raise ValueError("Duplicate or unexpected forecast lock entry")
        required.remove(name)
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{name} differs from forecast lock")
    if required:
        raise ValueError(f"Missing forecast lock entries {sorted(required)}")


def match(actual, expected, key="result"):
    if isinstance(expected, dict) and isinstance(actual, dict):
        if actual.keys() != expected.keys():
            raise ValueError(f"Different keys at {key}")
        for name in expected:
            match(actual[name], expected[name], f"{key}.{name}")
    elif isinstance(expected, list) and isinstance(actual, list):
        for i, (a, b) in enumerate(zip(actual, expected, strict=True)):
            match(a, b, f"{key}[{i}]")
    elif isinstance(expected, float):
        if not math.isclose(actual, expected, rel_tol=1e-10, abs_tol=1e-10):
            raise ValueError(f"{key} differs: {actual} vs {expected}")
    elif type(actual) is not type(expected) or actual != expected:
        raise ValueError(f"{key} differs: {actual} vs {expected}")


def independent(folder, forecasts, result):
    run = subprocess.run(
        ["Rscript", "--vanilla", str(ROOT / "verify.R"), str(folder), str(forecasts)],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
    )
    expected = {
        (scope, method) for scope in ("Finance", "Quarterly") for method in MODELS
    }
    for row in csv.DictReader(run.stdout.splitlines()):
        scope, method = row.pop("scope"), row.pop("method")
        expected.remove((scope, method))
        match({k: float(v) for k, v in row.items()}, result[scope]["metrics"][method])
    if expected:
        raise ValueError(f"Missing R metrics for {expected}")
    print("R agreed with Python on all 48 aggregate metrics.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="folder for public M4 inputs")
    parser.add_argument(
        "--with-r", action="store_true", help="also use independent R scorer"
    )
    args = parser.parse_args()
    check_lock()
    fetch(args.folder, evaluate=True)
    forecasts = ROOT / "forecasts.csv"
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "pairs.csv"
        result = evaluate(args.folder, forecasts, path)
        match(result, json.loads((ROOT / "scores.json").read_text()))
        print(json.dumps(result, indent=2, allow_nan=False))
        if args.with_r:
            independent(args.folder, forecasts, result)
        program = ROOT.parent / "skills/replay-claim/scripts/replay.py"
        output = subprocess.check_output(
            [
                sys.executable,
                str(program),
                "check",
                str(ROOT / "smape-plan.json"),
                str(path),
            ]
        )
        check = json.loads(output)
        expected = json.loads((ROOT / "paired.json").read_text())
        # Machine arithmetic can change the last decimal in the temporary CSV.
        for receipt in [check, expected]:
            receipt.pop("pairs_sha256")
        match(check, expected)
        print("Verified paired sMAPE and full OWA comparison.")


if __name__ == "__main__":
    main()
