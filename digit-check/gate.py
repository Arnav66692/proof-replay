"""Compare fixed digit classifiers on 64 pixel counts per example."""

import argparse
import io
import json
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from scipy.ndimage import rotate, shift
from scipy.spatial.distance import cdist
from scipy.stats import binomtest
from sklearn.svm import SVC

ARCHIVE = "0d7b054fea010270e9b3f06411c654c5e59547732ad626381980baffe0a23fb0"
MEMBERS = {
    "tra": ("e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd", 3823),
    "tes": ("6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8", 1797),
}
ARMS = ("raw", "rotated", "shifted")
SELECTED = ("shifted",)


def read_csv(raw):
    array = np.loadtxt(io.BytesIO(raw), delimiter=",", ndmin=2)
    if array.shape[1] != 65 or len(array) == 0:
        raise ValueError("Expected 64 pixel counts and one label per record")
    if not np.isfinite(array).all() or not np.equal(array, np.floor(array)).all():
        raise ValueError("All entries must be finite integers")
    pixels, labels = array[:, :64], array[:, 64]
    if np.any(array < 0) or np.any(labels > 9) or np.any(pixels > 16):
        raise ValueError("Pixel or label outside the allowed range")
    return pixels, labels.astype(int)


def dataset(path, split):
    data = path.read_bytes()
    if sha256(data).hexdigest() != ARCHIVE:
        raise ValueError("Archive mismatch")
    with ZipFile(io.BytesIO(data)) as archive:
        raw = archive.read("optdigits." + split)
    digest, count = MEMBERS[split]
    if sha256(raw).hexdigest() != digest:
        raise ValueError("Member mismatch")
    x, y = read_csv(raw)
    if len(x) != count:
        raise ValueError("Unexpected number of rows")
    return x, y


def augment(x, arm):
    if arm not in ARMS:
        raise ValueError("Unknown classifier")
    images = x.reshape(-1, 8, 8) / 16
    batches = [images]
    if arm == "rotated":
        for angle in (-9, 9):
            batches.append(
                rotate(
                    images,
                    angle,
                    axes=(1, 2),
                    reshape=False,
                    mode="grid-constant",
                    order=1,
                )
            )
    if arm == "shifted":
        for dy, dx in ((0, -0.5), (0, 0.5), (-0.5, 0), (0.5, 0)):
            batches.append(shift(images, (0, dy, dx), mode="grid-constant", order=1))
    return np.concatenate(batches).reshape(-1, 64)


def train(x, y, arm):
    features = augment(x, arm)
    labels = np.tile(y, len(features) // len(y))
    return SVC(C=10, gamma=0.25, kernel="rbf", cache_size=512).fit(features, labels)


def classify(models, x):
    if len(models) == 1:
        return models[0].predict(x / 16)
    scores = sum(model.decision_function(x / 16) for model in models)
    return models[0].classes_[np.argmax(scores, axis=1)]


def develop(path):
    x, y = dataset(path, "tra")
    fitted = {arm: train(x[:3000], y[:3000], arm) for arm in ARMS}
    choices = [[a] for a in ARMS] + [["rotated", "shifted"], list(ARMS)]
    records = []
    for choice in choices:
        models = [fitted[a] for a in choice]
        pred = classify(models, x[3000:])
        records.append(
            {
                "arms": choice,
                "correct": int(np.sum(pred == y[3000:])),
                "support_vectors": sum(len(m.support_) for m in models),
            }
        )
    winner = max(records, key=lambda r: (r["correct"], -r["support_vectors"]))
    return {
        "training": 3000,
        "validation": 823,
        "records": records,
        "selected": winner["arms"],
    }


def nearest(x, y, query):
    distances = cdist(query, x, "sqeuclidean")
    best = distances.argmin(axis=1)
    labels = y[best]
    tied = distances == distances.min(axis=1, keepdims=True)
    conflicting = (tied & (y[None, :] != labels[:, None])).any(axis=1)
    return labels, int(np.sum(tied.sum(axis=1) > 1)), int(conflicting.sum())


def counts(labels, before, after):
    good, new = labels == before, labels == after
    wins = int(np.sum(~good & new))
    losses = int(np.sum(good & ~new))
    total = len(labels)
    return {
        "n": total,
        "nearest_correct": int(good.sum()),
        "candidate_correct": int(new.sum()),
        "nearest_accuracy": float(good.mean()),
        "candidate_accuracy": float(new.mean()),
        "fixed": wins,
        "regressed": losses,
        "both_correct": int(np.sum(good & new)),
        "both_wrong": int(np.sum(~good & ~new)),
        "mcnemar_exploratory_p": float(binomtest(wins, wins + losses).pvalue)
        if wins + losses
        else 1.0,
        "beats_published_and_rerun": bool(
            100 * new.sum() > 98 * total and wins > losses
        ),
    }


def compare(train_data, test_data):
    x, y = train_data
    query, labels = test_data
    if set(y.tolist()) != set(range(10)):
        raise ValueError("Training requires all ten digits")
    models = [train(x, y, arm) for arm in SELECTED]
    candidate = classify(models, query)
    baseline, ties, conflicts = nearest(x, y, query)
    result = counts(labels, baseline, candidate)
    result.update(
        arms=SELECTED,
        training_rows=len(y),
        tied_neighbors=ties,
        conflicting_neighbor_labels=conflicts,
    )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(required=True, dest="task")
    for name in ("develop", "evaluate"):
        cmd.add_parser(name).add_argument("archive", type=Path)
    custom = cmd.add_parser("custom")
    custom.add_argument("training", type=Path)
    custom.add_argument("holdout", type=Path)
    args = parser.parse_args()
    if args.task == "develop":
        result = develop(args.archive)
    elif args.task == "evaluate":
        result = compare(dataset(args.archive, "tra"), dataset(args.archive, "tes"))
    else:
        result = compare(
            read_csv(args.training.read_bytes()), read_csv(args.holdout.read_bytes())
        )
        result["beats_rerun"] = result["fixed"] > result["regressed"]
        del result["beats_published_and_rerun"]
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
