"""Train a pooled eight-step forecast using only M4 Quarterly training prefixes."""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
from catboost import CatBoostRegressor

HORIZONS = np.arange(1, 9)
GROUPS = ("Demographic", "Finance", "Industry", "Macro", "Micro", "Other")
ORIGINS = (8, 12, 16, 20, 24, 28, 36, 44)
PARAMETERS = {
    "iterations": 310,
    "depth": 7,
    "learning_rate": 0.075,
    "loss_function": "MAE",
    "random_seed": 412,
    "thread_count": 4,
    "allow_writing_files": False,
    "verbose": False,
}


def read_training(folder):
    """Right-align complete histories. Exclude metadata except the domain."""
    ids = [f"Q{i}" for i in range(1, 24001)]
    domains = {}
    with (folder / "M4-info.csv").open(newline="") as source:
        for line in csv.DictReader(source):
            key = line["M4id"]
            if key.startswith("Q"):
                if key in domains or line["category"] not in GROUPS:
                    raise ValueError(f"duplicate or invalid metadata for {key}")
                domains[key] = line["category"]
    series = {}
    with (folder / "Quarterly-train.csv").open(newline="") as source:
        rows = csv.reader(source)
        next(rows)
        for key, *values in rows:
            while values and values[-1] == "":
                values.pop()
            if key in series or len(values) < 16:
                raise ValueError(f"duplicate or short training history for {key}")
            series[key] = np.asarray(values, dtype=float)
    if set(ids) != domains.keys() or set(ids) != series.keys():
        raise ValueError("incomplete Quarterly coverage")
    matrix = np.full((len(ids), max(map(len, series.values()))), np.nan)
    for i, key in enumerate(ids):
        history = series[key]
        if not np.isfinite(history).all() or (history <= 0).any():
            raise ValueError(f"invalid values for {key}")
        matrix[i, -len(history) :] = history
    return matrix, np.array([domains[key] for key in ids])


def seasonal(z):
    """Estimate additive seasonal deviations from a centered 2x4 moving average."""
    # Pad on the left so a longer series in the batch cannot change which
    # historical observations contribute to a shorter series' profile.
    missing = -z.shape[1] % 4
    if missing:
        z = np.pad(z, ((0, 0), (missing, 0)), constant_values=np.nan)
    smooth = (
        z[:, :-4] + 2 * z[:, 1:-3] + 2 * z[:, 2:-2] + 2 * z[:, 3:-1] + z[:, 4:]
    ) / 8
    difference = z[:, 2:-2] - smooth
    by_phase = difference.reshape(len(z), -1, 4)
    # The last centered residual is two observations before the last input.
    profile = np.roll(np.nanmean(by_phase, axis=1), 2, axis=1)
    profile -= profile.mean(axis=1, keepdims=True)
    signal = (profile**2).mean(axis=1)
    power = np.nanmean(difference**2, axis=1)
    strength = signal / np.maximum(power, 1e-10)
    return profile, strength


def design(x, domain):
    """One row per origin and horizon. No intermediate observations are fed back."""
    n = len(x)
    last = x[:, -1]
    yearly = x[:, 4:] - x[:, :-4]
    denominator = np.nanmean(abs(yearly), axis=1)
    scale = np.maximum(
        0.5 * (denominator + np.nanmean(abs(yearly[:, -12:]), axis=1)), 1e-6 * last
    )
    z = (x - last[:, None]) / scale[:, None]
    length = np.isfinite(z).sum(axis=1)
    # The same seasonal phase recurs at step 1 and step 5.
    phase = (HORIZONS - 1) % 4
    global_profile, strength = seasonal(z)
    recent_profile, recent_strength = seasonal(z[:, -20:])
    seasonal_delta = global_profile[:, phase] - global_profile[:, [-1]]
    local_delta = recent_profile[:, phase] - recent_profile[:, [-1]]
    first = z[np.arange(n), -length]
    drift = -first / (length - 1)
    reliability = np.clip(1.6 * strength - 0.16 - 3 / length, 0, 1)
    anchor = seasonal_delta * reliability[:, None] + 0.5 * drift[:, None] * HORIZONS
    year_change = z[:, 4:] - z[:, :-4]
    increments = np.diff(z, axis=1)
    shared = [
        length,
        scale / last,
        denominator / scale,
        drift,
        strength,
        recent_strength,
        np.nanmean(abs(increments), axis=1),
        np.nanmean(abs(increments[:, -8:]), axis=1),
        np.nanstd(year_change, axis=1),
        np.nanstd(year_change[:, -12:], axis=1),
        *(domain == cat for cat in GROUPS),
        *z[:, -8:-1].T,
    ]
    for width in (8, 16, 32, 64):
        shared.extend(
            [
                np.nanmean(year_change[:, -width:], axis=1),
                np.nanmean(z[:, -width:], axis=1),
            ]
        )
    # Estimate drift on seasonally adjusted blocks with a range of lengths.
    profile = (global_profile + recent_profile) * 0.5 * reliability[:, None]
    adjusted = z[:, -24:] - profile[:, np.arange(-min(24, z.shape[1]), 0) % 4]
    for width in (8, 16, 24):
        y = adjusted[:, -width:]
        t = np.where(np.isnan(y), np.nan, np.arange(1 - y.shape[1], 1))
        t -= np.nanmean(t, axis=1, keepdims=True)
        slope = np.nansum(t * y, axis=1) / np.nansum(t**2, axis=1)
        shared.extend([slope, np.nanmean(y, axis=1) - adjusted[:, -1]])
    recent = np.diff(adjusted[:, -4:], axis=1)
    shared.extend(
        [
            *recent.T,
            np.nanmean(year_change, axis=1),
            np.nanmedian(year_change, axis=1),
            np.nanmedian(year_change[:, -12:], axis=1),
        ]
    )
    horizon_features = [
        np.broadcast_to(HORIZONS, (n, 8)),
        seasonal_delta,
        local_delta,
        anchor,
        z[:, -4:][:, phase],
        z[:, -8:-4][:, phase],
        global_profile[:, phase],
        recent_profile[:, phase],
        year_change[:, -4:][:, phase],
    ]
    features = np.column_stack(
        [
            np.repeat(np.column_stack(shared), 8, axis=0),
            np.stack(horizon_features, axis=-1).reshape(n * 8, -1),
        ]
    )
    return (
        features.astype(np.float32),
        last[:, None] + scale[:, None] * anchor,
        scale[:, None],
    )


def train_forecast(x, domain):
    """Fit corrections on truncated histories, then predict once at the end."""
    inputs, labels = [], []
    for back in ORIGINS:
        if back + 8 > x.shape[1]:
            continue
        valid = np.isfinite(x[:, -back - 8])
        if not valid.any():
            continue
        prefix = x[valid, :-back]
        values = x[valid, -back:][:, :8]
        features, base, scale = design(prefix, domain[valid])
        inputs.append(features)
        labels.append(((values - base) / scale).ravel())
    if not inputs:
        raise ValueError("need a training prefix of 8 periods followed by 8 labels")
    model = CatBoostRegressor(**PARAMETERS)
    model.fit(np.vstack(inputs), np.concatenate(labels))
    features, base, scale = design(x, domain)
    change = model.predict(features, thread_count=4).reshape(-1, 8)
    return np.maximum(0, base + scale * change), np.maximum(0, base)


def blend(boosted, anchor):
    return 0.8 * boosted + 0.2 * anchor


def validate(train, groups):
    prefix = train[:, :-8]
    target = train[:, -8:]
    scale = np.nanmean(abs(prefix[:, 4:] - prefix[:, :-4]), axis=1)
    pred, anchor = train_forecast(prefix, groups)
    candidates = {
        "last": np.repeat(prefix[:, [-1]], 8, axis=1),
        "seasonal": np.tile(prefix[:, -4:], 2),
        "anchor": anchor,
        "boosted": pred,
        "blend": blend(pred, anchor),
    }
    result = {}
    for name, values in candidates.items():
        abs_error = abs(target - values)
        result[name] = {}
        for label, keep in [
            ("Finance", groups == "Finance"),
            ("Quarterly", np.ones(len(groups), bool)),
        ]:
            ok = keep & (scale > 0)
            result[name][label] = {
                "n": int(ok.sum()),
                "undefined": int((keep & ~ok).sum()),
                "smape": (200 * abs_error[ok] / (target[ok] + values[ok])).mean(),
                "mase": (abs_error[ok] / scale[ok, None]).mean(),
            }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--validation", action="store_true")
    args = parser.parse_args()
    x, domain = read_training(args.folder)
    if args.validation:
        result = validate(x, domain)
        with args.output.open("x") as output:
            json.dump(result, output, indent=2, allow_nan=False)
            output.write("\n")
        return
    forecast = blend(*train_forecast(x, domain))
    if not np.isfinite(forecast).all():
        raise ValueError("nonfinite forecast")
    with args.output.open("x", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["id", *(f"h{step}" for step in HORIZONS)])
        for i, row in enumerate(forecast, 1):
            writer.writerow([f"Q{i}", *(f"{v:.8f}" for v in row)])


if __name__ == "__main__":
    main()
