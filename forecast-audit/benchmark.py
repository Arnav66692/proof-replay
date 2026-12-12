"""Reproduce the pinned comparison and simulated release-time audit offline."""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import defaultdict
from dataclasses import fields
from datetime import datetime
from pathlib import Path
from time import perf_counter

import audit
import panel

EXPECTED = {"future": 126, "late": 126, "revision": 117}
EVIDENCE = Path(__file__).with_name("evidence.json")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def reference(rows, f, mode="asof", max_age=None):
    """Slow, stateless eligibility check. Rebuild the full history for each key."""
    at = f.as_of or f.cutoff
    candidates = [r for r in rows
                  if r.series == f.series and r.available_at <= f.cutoff and r.observed_at <= at
                  and (max_age is None or f.cutoff - r.observed_at <= max_age)]
    latest = {}
    for row in sorted(candidates, key=lambda r: (r.observed_at, r.available_at)):
        latest[row.observed_at] = row
    if mode == "exact" and at not in latest:
        return []
    return list(latest.values())


def verify_history(rows, checks, labels, width):
    """Verify each consumed window and label, and independently recompute EWMA."""
    groups = defaultdict(list)
    for row in rows:
        groups[row.series].append(row)
    errors = []
    counts = {"source_ids_checked": 0, "labels_checked": 0, "false_accepts": 0,
              "false_rejects": 0, "row_id_disagreements": 0, "diagnosis_disagreements": 0}
    for item in checks:
        f = item.forecast
        history = reference(groups[f.series], f)
        correct = tuple(r.row_id for r in history[-width:])
        require(len(correct) == width == len(item.expected_ids), f"short window for {f.forecast_id}")
        counts["source_ids_checked"] += len(correct)
        counts["row_id_disagreements"] += sum(a != b for a, b in zip(correct, item.expected_ids))
        reason = item.issues[0][1] if item.issues else None
        counts["labels_checked"] += 1
        counts["false_accepts"] += int(f.used_ids != correct and reason is None)
        counts["false_rejects"] += int(f.used_ids == correct and reason is not None)
        counts["diagnosis_disagreements"] += int(reason != labels[f.forecast_id])
        estimate = history[0].value
        for r in history[1:]:
            estimate = 0.94 * estimate + 0.06 * r.value
        errors.append(estimate - f.actual)
    require(not any(counts[k] for k in ("row_id_disagreements", "false_accepts",
                                        "false_rejects", "diagnosis_disagreements")),
            f"replay verification failed {counts}")
    return audit.metrics(errors), counts


def write_csv(path, items):
    """Export only into the requested local directory, for replay through the CLI."""
    names = [f.name for f in fields(items[0]) if f.name != "as_of"]
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(names)
        for item in items:
            values = [getattr(item, k) for k in names]
            writer.writerow(v.isoformat() if isinstance(v, datetime)
                            else "|".join(v) if isinstance(v, tuple) else v for v in values)


def run(data, export_dir=None):
    clean = panel.clean(data)
    n = clean["n"]
    require(n == 1224, "expected 9 × 136 forecasts")
    evidence = {"protocol": 1, "data_sha256": panel.SHA256, "source": panel.URL,
                "warmup_dates": panel.WARMUP, "series": len(data.values),
                "clean": clean, "seeded": {}, "verification": {}}
    examples, durations = {}, {}
    if export_dir:
        export_dir.mkdir(mode=0o700)
    for inject in (False, True):
        label = "seeded" if inject else "clean"
        for model, width in panel.WINDOWS.items():
            name = f"{label}-{model}"
            rows, forecasts, labels = panel.replay(data, model, inject=inject)
            if export_dir:
                if model == "persistence":
                    write_csv(export_dir / f"{label}-sources.csv", rows)
                write_csv(export_dir / f"{name}.csv", forecasts)
            start = perf_counter()
            by_id, checks = audit.check(rows, forecasts, model)
            checked = perf_counter()
            report = audit.score(by_id, checks)
            scored = perf_counter()
            key_hash = panel.keys_hash((f.series, f.cutoff, f.target_at) for f in forecasts)
            require(key_hash == clean["keys_sha256"], f"{name} keys drifted")
            require(report["matched"] == n, f"{name} dropped forecasts")
            require(report["first_reason_counts"] == (EXPECTED if inject else {}),
                    f"{name} unexpected counts")
            ewma, counts = verify_history(rows, checks, labels, width)
            durations[name] = {"validation_ms": 1000 * (checked - start),
                               "scoring_ms": 1000 * (scored - checked),
                               "verification_ms": 1000 * (perf_counter() - scored)}
            evidence["verification"][name] = {"keys_sha256": key_hash, **counts}
            if not inject:
                require(report["original"] == report["corrected"] == clean["pooled"][model],
                        f"{name} score drift")
                require(ewma == clean["pooled"]["ewma94"], "clean EWMA drift")
                continue
            examples[model] = audit.render(report)
            evidence["seeded"][model] = {k: v for k, v in report.items()
                                         if k not in ("first_bad", "first_change")}
            if model == "mean22":
                def choice(metric):
                    a, b = metric["rmse"], ewma["rmse"]
                    return "tie" if a == b else ("mean22" if a < b else "ewma94")

                evidence["exploratory_selection"] = {
                    "available_history_ewma94": ewma,
                    "lower_rmse_before": choice(report["original"]),
                    "lower_rmse_after": choice(report["corrected"]),
                }
    require(any(r["review_changes"] for r in evidence["seeded"].values()),
            "no simulated review change")
    return evidence, examples, durations


def compact(value):
    if isinstance(value, dict):
        return {k: compact(v) for k, v in value.items()}
    return round(value, 10) if isinstance(value, float) else value


def render(evidence, examples):
    clean = evidence["clean"]
    print("# UCI 247 · forecast audit\n")
    print(f"{clean['n']:,} matched next-date forecasts on nine series. "
          "The target is a squared daily change. Release clocks are simulated.\n")
    print("## Clean data\n")
    print("| Model | RMSE | MAE |\n|---|---:|---:|")
    for model, values in clean["pooled"].items():
        print(f"| {model} | {values['rmse']:.6f} | {values['mae']:.6f} |")
    print("\n## Injected defects\n")
    for model, text in examples.items():
        print(f"### {model}\n\n```text\n{text}\n```\n")
    diag = evidence["exploratory_selection"]
    print("## Exploratory comparison under the same simulated delays\n")
    print(f"Eligible EWMA RMSE {diag['available_history_ewma94']['rmse']:.6f}. "
          f"Lower RMSE before and after repair, respectively, "
          f"{diag['lower_rmse_before']} → {diag['lower_rmse_after']}.\n")
    print("Repaired IDs matched exhaustive selection. Diagnoses matched the injection schedule. "
          "Injected faults are synthetic. No publication timestamps came from the dataset.\n")
    print("[O. Akbilgic (2013), Istanbul Stock Exchange](https://doi.org/10.24432/C54P4J), "
          "[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). "
          "Daily changes scaled by 100 and squared.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="unmodified UCI 247 data.csv")
    parser.add_argument("--aggregate", action="store_true", help="emit only compact JSON evidence")
    parser.add_argument("--verify", action="store_true", help="compare to the saved evidence")
    parser.add_argument("--export-dir", type=Path, help="new private directory for replay CSVs")
    parser.add_argument("--timing", action="store_true", help="write stage durations to stderr")
    args = parser.parse_args()
    try:
        evidence, examples, times = run(panel.load(args.csv), args.export_dir)
        summary = compact(evidence)
        if args.verify:
            require(summary == json.loads(EVIDENCE.read_text(encoding="utf-8")),
                    "results differ from evidence.json")
            print("Verified evidence.json", file=sys.stderr)
        if args.timing:
            print(json.dumps(times, indent=2), file=sys.stderr)
        if args.aggregate:
            print(json.dumps(summary, sort_keys=True, indent=2, allow_nan=False))
        else:
            render(evidence, examples)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
