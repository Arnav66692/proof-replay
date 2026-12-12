"""Score a complete M4 Quarterly forecast against the original archived methods."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np

IDS = tuple(f"Q{i}" for i in range(1, 24_001))
REFERENCES = ("Naive2", "Theta", "Com", "ETS", "MLP", "RNN", "118")
MODELS = (*REFERENCES, "candidate")
HORIZON = 8
SEED = 412
DRAWS = 2_000


def ordered(rows, ids, path):
    if rows.keys() != set(ids):
        raise ValueError(f"{path.name}: missing or extra Quarterly IDs")
    return np.asarray([rows[key] for key in ids])


def finance_mask(path, ids=IDS, count=5_305):
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for entry in csv.DictReader(stream):
            key = entry["M4id"]
            if not key.startswith("Q"):
                continue
            if key in rows or (entry["Frequency"], entry["Horizon"], entry["SP"]) != (
                "4",
                "8",
                "Quarterly",
            ):
                raise ValueError(f"invalid or duplicate metadata for {key}")
            rows[key] = entry["category"] == "Finance"
    mask = ordered(rows, ids, path)
    if mask.sum() != count:
        raise ValueError("wrong size for Finance population")
    return mask


def read_values(path, kind, ids=IDS):
    """Read training scales or eight-step vectors. Never rely on row order."""
    rows = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        header = next(reader, [])
        if kind == "candidate":
            expected = ["id", *(f"h{i}" for i in range(1, HORIZON + 1))]
        elif kind == "archive":
            prefix = "X" if header[1:2] == ["X1"] else "F"
            expected = ["id", *(f"{prefix}{i}" for i in range(1, 49))]
        elif kind in ("train", "test"):
            expected = [f"V{i}" for i in range(1, len(header) + 1)]
        else:
            raise ValueError(f"unknown file type {kind}")
        if not header or header != expected:
            raise ValueError(f"{path.name}: unexpected header")
        for key, *values in reader:
            if kind == "archive" and not key.startswith("Q"):
                continue
            if key in rows:
                raise ValueError(f"{path.name}: duplicate {key}")
            if kind == "archive":
                # Other frequencies require up to 48 steps in the shared file.
                if len(values) != 48 or any(
                    x not in {"", "NA", "0", "0.0"} for x in values[HORIZON:]
                ):
                    raise ValueError(f"{path.name}: bad padding for {key}")
                values = values[:HORIZON]
            elif kind in ("train", "test"):
                while values and values[-1] == "":
                    values.pop()
            x = np.asarray(values, dtype=np.float64)
            if not np.isfinite(x).all():
                raise ValueError(f"{path.name}: nonfinite value for {key}")
            if kind == "train":
                if len(x) <= 4:
                    raise ValueError(f"insufficient history for {key}")
                scale = np.mean(np.abs(x[4:] - x[:-4]))
                if not np.isfinite(scale) or scale <= 0:
                    raise ValueError(f"undefined MASE scale for {key}")
                rows[key] = scale
            elif len(x) == HORIZON:
                rows[key] = x
            else:
                raise ValueError(f"{path.name}: wrong horizon for {key}")
    return ordered(rows, ids, path)


def losses(actual, forecast, scale):
    """Return the sMAPE and MASE contributions for each series."""
    if actual.shape != forecast.shape or scale.shape != (len(actual),):
        raise ValueError("misaligned inputs")
    with np.errstate(over="raise", invalid="raise", divide="raise"):
        error = np.abs(actual - forecast)
        denominator = np.abs(actual) + np.abs(forecast)
        if np.any(denominator == 0) or np.any(scale <= 0):
            raise ValueError("undefined sMAPE or MASE")
        smape = np.mean(200 * error / denominator, axis=1)
        mase = np.mean(error, axis=1) / scale
    scores = np.column_stack((smape, mase))
    if not np.isfinite(scores).all():
        raise ValueError("nonfinite error")
    return scores


def owa(errors):
    """Input ends in (models, metrics), with Naive2 first."""
    naive = errors[..., :1, :]
    if np.any(naive <= 0) or not np.isfinite(errors).all():
        raise ValueError("undefined OWA")
    return (errors / naive).mean(axis=-1)


def intervals(errors, draws=DRAWS):
    """Resample series jointly. Recompute both Naive2 denominators every draw."""
    rng = np.random.default_rng(SEED)
    n = len(errors)
    gaps = []
    for start in range(0, draws, 32):
        indices = rng.integers(n, size=(min(32, draws - start), n))
        counts = np.stack([np.bincount(row, minlength=n) for row in indices])
        means = np.einsum("bi,imk->bmk", counts.astype(float), errors) / n
        sampled = owa(means)
        gaps.append(sampled[:, -1:] - sampled[:, :-1])
    return np.percentile(np.concatenate(gaps), [2.5, 97.5], axis=0).T


def summarize(errors):
    means = errors.mean(axis=0)
    scores = owa(means)
    bounds = intervals(errors)
    metrics = {}
    comparisons = {}
    for j, name in enumerate(MODELS):
        metrics[name] = dict(smape=means[j, 0], mase=means[j, 1], owa=scores[j])
        if name == "candidate":
            continue
        diff = errors[:, -1, 0] - errors[:, j, 0]
        comparisons[name] = {
            "owa_delta": scores[-1] - scores[j],
            "owa_delta_ci95": bounds[j].tolist(),
            "smape_wins": int((diff < 0).sum()),
            "smape_ties": int((diff == 0).sum()),
            "smape_losses": int((diff > 0).sum()),
        }
    return {
        "series": len(errors),
        "targets": HORIZON * len(errors),
        "passed": all(comparisons[k]["owa_delta"] < 0 for k in ("Naive2", "Theta")),
        "metrics": metrics,
        "comparisons": comparisons,
    }


def evaluate(folder, forecasts, pairs=None):
    mask = finance_mask(folder / "M4-info.csv")
    scale = read_values(folder / "Quarterly-train.csv", "train")
    actual = read_values(folder / "Quarterly-test.csv", "test")
    candidate = read_values(forecasts, "candidate")
    refs = [
        losses(actual, read_values(folder / f"submission-{k}.csv", "archive"), scale)
        for k in REFERENCES
    ]
    errors = np.stack([*refs, losses(actual, candidate, scale)], axis=1)
    report = {
        "Finance": summarize(errors[mask]),
        "Quarterly": summarize(errors),
        "bootstrap": {"seed": SEED, "draws": DRAWS},
    }
    if pairs is not None:
        with pairs.open("x", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["id", "group", "baseline", "candidate"])
            for key, row in zip(IDS, errors, strict=True):
                writer.writerow([key, key, row[MODELS.index("Theta"), 0], row[-1, 0]])
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument(
        "--pairs", type=Path, help="new CSV of Theta and candidate sMAPE"
    )
    args = parser.parse_args()
    result = evaluate(args.folder, args.forecasts, args.pairs)
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
