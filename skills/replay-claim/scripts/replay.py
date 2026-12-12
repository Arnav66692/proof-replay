"""Freeze a population and evaluate mean scores on those exact pairs. Python 3.10+."""

import argparse
import csv
import hashlib
import io
import json
import math
import random
import sys
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

SEED = 412
DRAWS = 2000


def number(value):
    """Parse exact base-ten values. Bound precision before expanding to integers."""
    try:
        x = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("Expected a decimal number") from exc
    if (
        not x.is_finite()
        or len(x.as_tuple().digits) > 80
        or abs(x.as_tuple().exponent) > 250
    ):
        raise ValueError(
            "Use finite scores with at most 80 digits and exponents within ±250"
        )
    if not math.isfinite(float(x)):
        raise ValueError("Score outside supported range")
    return x


def read_table(path, scores=False):
    data = path.read_bytes()
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    header = ["id", "group"] + (["baseline", "candidate"] if scores else [])
    if next(rows, None) != header:
        raise ValueError("Expected columns " + ",".join(header))
    table = {}
    for line, row in enumerate(rows, 2):
        if len(row) != len(header) or any(not x or x.strip() != x for x in row[:2]):
            raise ValueError(f"Invalid fields on record {line}")
        key, group, *values = row
        if key in table:
            raise ValueError(f"Duplicate id on record {line}")
        table[key] = (group, *(number(v) for v in values))
    if not table:
        raise ValueError("No observations")
    return table, hashlib.sha256(data).hexdigest()


def population(table):
    keys = sorted((key, values[0]) for key, values in table.items())
    encoded = json.dumps(keys, ensure_ascii=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def plan(table, metric, direction, minimum):
    if (
        direction not in ("lower", "higher")
        or not isinstance(metric, str)
        or not metric.strip()
    ):
        raise ValueError("Specify the metric and direction")
    if number(minimum) < 0:
        raise ValueError("Minimum gain cannot be negative")
    return {
        "version": 1,
        "metric": metric,
        "direction": direction,
        "minimum": str(minimum),
        "rows": len(table),
        "population_sha256": population(table),
    }


def interval(blocks):
    # Each draw is a ratio of sums. Treat large and small clusters as intact units.
    if len(blocks) < 2:
        return None
    rng = random.Random(SEED)
    draws = []
    for _ in range(DRAWS):
        sample = rng.choices(blocks, k=len(blocks))
        total, count = zip(*sample)
        draws.append(Fraction(sum(total), sum(count)))
    draws.sort()
    return [draws[DRAWS // 40], draws[-1 - DRAWS // 40]]


def compare(spec, table, show_ids=False):
    expected = plan(table, spec["metric"], spec["direction"], spec["minimum"])
    if expected != spec:
        raise ValueError(
            "Plan mismatch. Check version, missing or extra ids and changed groups"
        )
    sign = 1 if spec["direction"] == "higher" else -1
    # All decisions use exact integers, including deletion tests on decimal ties.
    minimum = number(spec["minimum"])
    exponent = min(v.as_tuple().exponent for _, a, b in table.values() for v in (a, b))
    unit = 10 ** -min(exponent, minimum.as_tuple().exponent, 0)

    def units(x):
        numerator, denominator = x.as_integer_ratio()
        return numerator * unit // denominator

    limit = units(minimum)
    by_group = defaultdict(list)
    base = candidate = wins = losses = 0
    for group, before, after in table.values():
        a, b = units(before), units(after)
        delta = sign * (b - a)
        base += a
        candidate += b
        by_group[group].append(delta)
        wins += delta > 0
        losses += delta < 0
    n = len(table)
    groups = sorted(by_group)
    blocks = [(sum(by_group[g]), len(by_group[g])) for g in groups]
    total = sign * (candidate - base)
    passes = total > limit * n
    ci = interval(blocks)
    flips = []
    if len(groups) > 1:
        for name, (value, size) in zip(groups, blocks):
            if (total - value > limit * (n - size)) != passes:
                flips.append(name)
    verdict = "below_gate"
    if passes:
        verdict = "sensitive" if flips else "uncertain"
        if not flips and len(groups) >= 10 and ci and ci[0] > limit:
            verdict = "supported"
    result = dict(
        **spec,
        groups=len(groups),
        baseline=base / (unit * n),
        candidate=candidate / (unit * n),
        gain=total / (unit * n),
        wins=wins,
        ties=n - wins - losses,
        losses=losses,
        gain_interval_95=[float(x / unit) for x in ci] if ci else None,
        bootstrap_draws=DRAWS if ci else 0,
        seed=SEED,
        single_group_reversals=len(flips) if ci else None,
        verdict=verdict,
    )
    if show_ids:
        result["reversing_groups"] = flips
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    freeze = commands.add_parser(
        "freeze", help="Commit to expected ids, groups and metric"
    )
    freeze.add_argument("cohort", type=Path)
    freeze.add_argument("plan", type=Path)
    freeze.add_argument("--metric", required=True)
    freeze.add_argument("--direction", choices=["lower", "higher"], required=True)
    freeze.add_argument("--minimum", default="0")
    check = commands.add_parser("check", help="Check all rows and print a JSON receipt")
    check.add_argument("plan", type=Path)
    check.add_argument("pairs", type=Path)
    check.add_argument("--show-ids", action="store_true")
    check.add_argument("--require-gain", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.action == "freeze":
            cohort, _ = read_table(args.cohort)
            spec = plan(cohort, args.metric, args.direction, args.minimum)
            with args.plan.open("x", encoding="utf-8") as output:
                print(json.dumps(spec, indent=2, allow_nan=False), file=output)
            return 0
        raw = args.plan.read_bytes()
        pairs, digest = read_table(args.pairs, scores=True)
        receipt = compare(json.loads(raw), pairs, args.show_ids)
        receipt.update(plan_sha256=hashlib.sha256(raw).hexdigest(), pairs_sha256=digest)
        print(json.dumps(receipt, indent=2, allow_nan=False))
        return int(args.require_gain and receipt["verdict"] != "supported")
    except (
        KeyError,
        OSError,
        ValueError,
        TypeError,
        ArithmeticError,
        csv.Error,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
