"""Deterministic UCI Optdigits benchmark model. See PLAN.md for provenance."""

import json
from hashlib import sha256
from operator import mul
from pathlib import Path
from zipfile import ZipFile

Row = tuple[list[int], int]
ARCHIVE_SHA256 = "0d7b054fea010270e9b3f06411c654c5e59547732ad626381980baffe0a23fb0"
TRAIN_SHA256 = "e1b683cc211604fe8fd8c4417e6a69f31380e0c61d4af22e93cc21e9257ffedd"
TEST_SHA256 = "6ebb3d2fee246a4e99363262ddf8a00a3c41bee6014c373ed9d9216ba7f651b8"


def _rows(source: ZipFile, name: str, digest: str, count: int) -> list[Row]:
    raw = source.read(name)
    if sha256(raw).hexdigest() != digest:
        raise ValueError(f"{name} SHA-256 mismatch")
    rows = []
    for number, line in enumerate(raw.splitlines(), 1):
        *x, y = map(int, line.split(b","))
        if len(x) != 64 or not 0 <= y <= 9 or any(v < 0 or v > 16 for v in x):
            raise ValueError(f"invalid {name} row {number}")
        rows.append((x, y))
    if len(rows) != count:
        raise ValueError(f"expected {count} rows in {name}")
    return rows


def load(archive: Path) -> tuple[list[Row], list[Row], list[Row]]:
    """Return fitting, approval and writer-independent test rows in file order."""
    with archive.open("rb") as stream:
        if sha256(stream.read()).hexdigest() != ARCHIVE_SHA256:
            raise ValueError("Optdigits archive SHA-256 mismatch")
        with ZipFile(stream) as source:
            training = _rows(source, "optdigits.tra", TRAIN_SHA256, 3823)
            test = _rows(source, "optdigits.tes", TEST_SHA256, 1797)
    fit = [row for i, row in enumerate(training) if i % 5]
    return fit, training[::5], test


def _classify(weights: list[list[int]], inputs: list[int]) -> int:
    # max returns the first class attaining the highest score.
    return max(range(10), key=lambda digit: sum(map(mul, weights[digit], inputs)))


def train(fit: list[Row]) -> tuple[bytes, bytes, bytes]:
    """Return the first epoch's weights, then two sequential integer deltas."""
    weights = [[0] * 65 for _ in range(10)]
    components = []
    for _ in range(3):
        before = [row.copy() for row in weights]
        for x, label in fit:
            inputs = x + [1]
            guess = _classify(weights, inputs)
            if guess != label:
                for j, value in enumerate(inputs):
                    weights[label][j] += value
                    weights[guess][j] -= value
        delta = [[a - b for a, b in zip(new, old)] for new, old in zip(weights, before)]
        components.append(json.dumps(delta, separators=(",", ":")).encode("ascii"))
    base, patch_a, patch_b = components
    return base, patch_a, patch_b


def predict(components: list[bytes], features: list[list[int]]) -> list[int]:
    """Add selected deltas to the base, allowing partial states for measurement."""
    if not components:
        raise ValueError("missing base")
    weights = [[0] * 65 for _ in range(10)]
    for raw in components:
        matrix = json.loads(raw)
        if not isinstance(matrix, list) or len(matrix) != 10:
            raise ValueError("expected ten class rows")
        for row, delta in zip(weights, matrix):
            if not isinstance(delta, list) or len(delta) != 65 or any(type(v) is not int for v in delta):
                raise ValueError("expected 64 integer weights and a final integer bias")
            for j, value in enumerate(delta):
                row[j] += value
    if any(len(x) != 64 for x in features):
        raise ValueError("expected 64 features per example")
    return [_classify(weights, x + [1]) for x in features]
