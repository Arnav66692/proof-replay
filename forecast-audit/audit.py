"""Audit the exact inputs of logged one-series-at-a-time forecasts."""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from bisect import bisect_right, insort
from collections import Counter, defaultdict
from dataclasses import dataclass, fields
from datetime import datetime, timedelta, timezone
from pathlib import Path

def window_width(model: str) -> int:
    if model == "persistence":
        return 1
    match = re.fullmatch(r"mean([1-9][0-9]*)", model)
    if not match:
        raise ValueError("expected persistence or meanN with a positive window, e.g. mean22")
    return int(match.group(1))


@dataclass(frozen=True)
class Source:
    row_id: str
    series: str
    observed_at: datetime
    available_at: datetime
    value: float


@dataclass(frozen=True)
class Forecast:
    forecast_id: str
    series: str
    cutoff: datetime
    target_at: datetime
    actual: float
    threshold: float
    used_ids: tuple[str, ...]
    as_of: datetime | None = None


@dataclass(frozen=True)
class Check:
    forecast: Forecast
    expected_ids: tuple[str, ...]
    issues: tuple[tuple[int, str], ...]


def require_utc(*times: datetime) -> None:
    if any(t.utcoffset() != timedelta(0) for t in times):
        raise ValueError("internal timestamps must be normalized to UTC")


def validate(sources: list[Source], forecasts: list[Forecast], width: int) -> dict[str, Source]:
    if not sources or not forecasts:
        raise ValueError("empty sources or forecasts")
    by_id, last_release, vintages = {}, {}, set()
    for s in sources:
        require_utc(s.observed_at, s.available_at)
        if not math.isfinite(s.value):
            raise ValueError(f"non-finite value at {s.row_id}")
        if s.row_id in by_id:
            raise ValueError(f"duplicate row_id {s.row_id}")
        key = (s.series, s.observed_at, s.available_at)
        if key in vintages:
            raise ValueError(f"ambiguous vintage {s.row_id}")
        if s.observed_at > s.available_at:
            raise ValueError(f"{s.row_id} released before observation")
        if s.series in last_release and last_release[s.series] > s.available_at:
            raise ValueError(f"release order reversed at {s.row_id}")
        last_release[s.series] = s.available_at
        vintages.add(key)
        by_id[s.row_id] = s
    seen, keys = set(), set()
    for f in forecasts:
        require_utc(f.cutoff, f.target_at, f.as_of or f.cutoff)
        if not math.isfinite(f.actual) or not math.isfinite(f.threshold):
            raise ValueError(f"non-finite actual or threshold at {f.forecast_id}")
        key = (f.series, f.cutoff, f.target_at)
        if f.forecast_id in seen or key in keys:
            raise ValueError(f"duplicate forecast ID or key at {f.forecast_id}")
        if f.cutoff >= f.target_at or (f.as_of and f.as_of > f.cutoff):
            raise ValueError(f"require as_of <= cutoff < target_at at {f.forecast_id}")
        if len(f.used_ids) != width or any(not key.strip() for key in f.used_ids):
            raise ValueError(f"{f.forecast_id} needs {width} consumed IDs")
        keys.add(key)
        seen.add(f.forecast_id)
    return by_id


def check(sources: list[Source], forecasts: list[Forecast], model: str = "persistence",
          mode: str = "asof", max_age: timedelta | None = None
          ) -> tuple[dict[str, Source], list[Check]]:
    """Sweep release time, keeping one visible vintage per observation."""
    width = window_width(model)
    by_id = validate(sources, forecasts, width)
    if mode not in ("asof", "exact") or (max_age is not None and max_age < timedelta()):
        raise ValueError("invalid join mode or age")
    pending = defaultdict(list)
    for s in sources:
        pending[s.series].append(s)
    cursor = Counter()
    times = defaultdict(list)
    visible = defaultdict(dict)
    checks = []
    for f in sorted(forecasts, key=lambda x: (x.cutoff, x.series, x.forecast_id)):
        group = f.series
        rows, events, live = pending[group], times[group], visible[group]
        while cursor[group] < len(rows) and rows[cursor[group]].available_at <= f.cutoff:
            s = rows[cursor[group]]
            cursor[group] += 1
            if s.observed_at not in live:
                insort(events, s.observed_at)
            live[s.observed_at] = s.row_id
        at = f.as_of or f.cutoff
        end = bisect_right(events, at)
        start = end - width
        enough = start >= 0 and (mode == "asof" or events[end - 1] == at)
        if enough and max_age is not None:
            enough = f.cutoff - events[start] <= max_age
        expected = tuple(live[t] for t in events[start:end]) if enough else ()
        issues = []
        for i, row_id in enumerate(f.used_ids):
            row = by_id.get(row_id)
            if row is None:
                reason = "unknown_id"
            elif row.series != group:
                reason = "wrong_series"
            elif row.observed_at > f.cutoff:
                reason = "future"
            elif row.observed_at > at:
                reason = "after_as_of"
            elif row.available_at > f.cutoff:
                reason = "revision" if row.observed_at in live else "late"
            elif max_age is not None and f.cutoff - row.observed_at > max_age:
                reason = "expired"
            elif live[row.observed_at] != row_id:
                reason = "superseded"
            elif not expected:
                reason = "no_match"
            elif expected[i] != row_id:
                reason = "wrong_lag"
            else:
                continue
            issues.append((i, reason))
        # Removing one delayed source can shift the whole window. Name the
        # offending source before any resulting positional differences.
        issues.sort(key=lambda pair: pair[1] in ("wrong_lag", "no_match"))
        checks.append(Check(f, expected, tuple(issues)))
    return by_id, checks


def metrics(errors: list[float]) -> dict | None:
    if not errors:
        return None
    if not all(map(math.isfinite, errors)):
        raise ValueError("forecast error overflow")
    n = len(errors)
    return {"n": n, "mae": math.fsum(map(abs, errors)) / n,
            "rmse": math.sqrt(math.fsum(e ** 2 for e in errors) / n)}


def describe(row):
    if row is None:
        return None
    return {"id": row.row_id, "series": row.series,
            "observed_at": row.observed_at.isoformat(),
            "available_at": row.available_at.isoformat()}


def score(by_id: dict[str, Source], checks: list[Check], details: bool = False) -> dict:
    def predict(ids):
        return math.fsum(by_id[key].value for key in ids) / len(ids)

    before, after = [], []
    counts = Counter()
    violations = []
    flips = 0
    first_bad = first_flip = None
    for item in checks:
        f = item.forecast
        paired = bool(item.expected_ids) and all(key in by_id for key in f.used_ids)
        if paired:
            original, repaired = predict(f.used_ids), predict(item.expected_ids)
            before.append(original - f.actual)
            after.append(repaired - f.actual)
        if not item.issues:
            continue
        i, reason = item.issues[0]
        counts[reason] += 1
        example = {"forecast_id": f.forecast_id, "series": f.series,
                   "cutoff": f.cutoff.isoformat(), "target_at": f.target_at.isoformat(),
                   "as_of": (f.as_of or f.cutoff).isoformat(), "reason": reason,
                   "slot": i + 1, "used_id": f.used_ids[i], "used": describe(by_id.get(f.used_ids[i])),
                   "expected": describe(by_id[item.expected_ids[i]]) if item.expected_ids else None}
        if paired:
            was, now = original >= f.threshold, repaired >= f.threshold
            example.update(original=original, corrected=repaired, actual=f.actual,
                           original_abs_error=abs(before[-1]), corrected_abs_error=abs(after[-1]),
                           threshold=f.threshold, review_before=was, review_after=now)
            if was != now:
                flips += 1
                first_flip = first_flip or example
        first_bad = first_bad or example
        if details:
            violations.append(dict(example, used_ids=f.used_ids, expected_ids=item.expected_ids,
                                   issues=[{"slot": j + 1, "reason": why} for j, why in item.issues]))
    return {"status": "DENY" if counts else "PASS", "forecasts": len(checks),
            "flagged": sum(counts.values()), "first_reason_counts": dict(counts),
            "matched": len(before), "excluded": len(checks) - len(before),
            "original": metrics(before), "corrected": metrics(after),
            "review_changes": flips, "first_bad": first_bad, "first_change": first_flip,
            **({"violations": violations} if details else {})}


def timestamp(value: str) -> datetime:
    pattern = (r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?"
               r"(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)")
    if not re.fullmatch(pattern, value, re.ASCII) or value.endswith("-00:00"):
        raise ValueError("expected timestamp with explicit UTC offset and seconds")
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def read_rows(path, kind):
    result = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream, strict=True)
        required = [field.name for field in fields(kind)]
        columns = reader.fieldnames or []
        valid = [required, required[:-1]] if kind is Forecast else [required]
        if sorted(columns) not in [sorted(names) for names in valid]:
            raise ValueError(f"{path.name} expected columns {', '.join(required)}")
        for row in reader:
            try:
                if None in row:
                    raise ValueError("extra field")
                for name, v in row.items():
                    if not v or v.strip() != v or not v.isprintable():
                        raise ValueError(f"missing, padded or non-printable {name}")
                if kind is Source:
                    if "|" in row["row_id"]:
                        raise ValueError("row_id cannot contain |")
                    result.append(Source(row["row_id"], row["series"], timestamp(row["observed_at"]),
                                         timestamp(row["available_at"]), float(row["value"])))
                else:
                    result.append(Forecast(row["forecast_id"], row["series"], timestamp(row["cutoff"]),
                                           timestamp(row["target_at"]), float(row["actual"]),
                                           float(row["threshold"]), tuple(row["used_ids"].split("|")),
                                           timestamp(row["as_of"]) if "as_of" in row else None))
            except ValueError as exc:
                raise ValueError(f"{path.name} line {reader.line_num}: {exc}") from exc
    return result


def describe_case(item: dict) -> str:
    used = item["used"]
    expected = item["expected"]
    lines = [
        f"{item['forecast_id']} · {item['series']} · {item['reason']} at slot {item['slot']}",
        f"Cutoff {item['cutoff']} · target {item['target_at']}",
        f"Used {item['used_id']}" + (
            f" · observed {used['observed_at']} · released {used['available_at']}" if used else " (unknown)"),
        f"Expected {expected['id']}" if expected else "No eligible replacement window",
    ]
    if "original" in item:
        before, after = ("review" if flag else "skip"
                         for flag in (item["review_before"], item["review_after"]))
        lines.append(f"Forecast {item['original']:.9g} → {item['corrected']:.9g} · "
                     f"absolute error {item['original_abs_error']:.9g} → {item['corrected_abs_error']:.9g}")
        lines.append(f"Threshold ≥ {item['threshold']:.9g} · {before} → {after}")
    else:
        lines.append("Excluded from both scores")
    return "\n".join(lines)


def render(report: dict) -> str:
    counts = ", ".join(f"{key} {n}" for key, n in report["first_reason_counts"].items())
    lines = [f"{report['status']} · {report['flagged']} of {report['forecasts']} flagged"
             + (f" ({counts})" if counts else ""),
             f"{report['matched']} matched · {report['excluded']} excluded · "
             f"{report['review_changes']} review changes"]
    if report["matched"]:
        for key in ("rmse", "mae"):
            lines.append(f"{key.upper()} {report['original'][key]:.9g} → {report['corrected'][key]:.9g}")
    if report["first_bad"]:
        lines.extend(["", "First bad source", describe_case(report["first_bad"])])
    if report["first_change"] and report["first_change"] != report["first_bad"]:
        lines.extend(["", "First review change", describe_case(report["first_change"])])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", type=Path)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("--model", default="persistence",
                        help="persistence (default) or meanN for a trailing mean, e.g. mean22")
    parser.add_argument("--mode", choices=("asof", "exact"), default="asof")
    parser.add_argument("--max-age-seconds", type=int)
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--details", action="store_true",
                        help="include all flagged forecasts and their complete ID windows in JSON")
    output.add_argument("--text", action="store_true", help="print a concise report instead of JSON")
    args = parser.parse_args(argv)
    try:
        age = None if args.max_age_seconds is None else timedelta(seconds=args.max_age_seconds)
        sources = read_rows(args.sources, Source)
        forecasts = read_rows(args.forecasts, Forecast)
        report = score(*check(sources, forecasts, args.model, args.mode, age), details=args.details)
        report.update(model=args.model, mode=args.mode, max_age_seconds=args.max_age_seconds)
        print(render(report) if args.text else json.dumps(report, indent=2, allow_nan=False))
        return int(report["status"] == "DENY")
    except (ValueError, OSError, csv.Error, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
