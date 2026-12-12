"""Reproduce the fixed Optdigits experiment with isolated local stores."""

import argparse
import json
import multiprocessing
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
from zipfile import BadZipFile

import bundle
import digits

NODE = Path(__file__).with_name("reader.mjs")
EXIT = 86
CUTS = ("before", "middle", "after", "clean")
# The two rollback schedules differ only for loose files.
ACTIONS = ("install", "remove_A_first", "remove_B_first")
BASE = "base"
FULL = "base+A+B"
INCOMPLETE = "writer_failed"


def evaluation(name, parts, validation):
    predictions = digits.predict(parts, [x for x, _ in validation])
    correct = sum(y == guess for (_, y), guess in zip(validation, predictions))
    return {
        "id": f"optdigits-v1-{name}",
        "stack": bundle.fingerprint(parts),
        "approved": 5 * correct >= 4 * len(validation),
        "metrics": {"correct": correct, "count": len(validation)},
    }


def prepare(mode, store, install, parts, evaluations):
    base, a, b = parts
    if mode == "bundle":
        old = bundle.pack(store, base, [], evaluations[BASE])
        bundle.activate(store, old)
        patches = [(bundle.fingerprint(parts[:i]), parts[i]) for i in (1, 2)]
        new = bundle.pack(store, base, patches, evaluations[FULL])
        if not install:
            bundle.activate(store, new)
        return new

    store.mkdir()
    (store / "base").write_bytes(base)
    for name, data in (("A", a), ("B", b)):
        (store / ("staged_" + name)).write_bytes(data)
        if not install:
            (store / name).write_bytes(data)
    return None


def transition(mode, store, action, key, cut):
    """Run only in a child. Stop without cleanup at a real filesystem boundary."""
    if cut == "before":
        os._exit(EXIT)
    if mode == "bundle":
        replace = os.replace

        def swap(src, dst):
            if Path(dst) != store / "HEAD":
                raise RuntimeError("unexpected replacement")
            if cut == "middle":
                os._exit(EXIT)
            replace(src, dst)
            if cut == "after":
                os._exit(EXIT)

        with patch.object(os, "replace", swap):
            change = bundle.activate if action == "install" else bundle.rollback
            change(store, key)
    else:
        order = "BA" if action == "remove_B_first" else "AB"
        for index, name in enumerate(order):
            if action == "install":
                bundle.publish(store / name, (store / ("staged_" + name)).read_bytes())
            else:
                (store / name).unlink(missing_ok=True)
            if cut == ("middle", "after")[index]:
                os._exit(EXIT)


def run_child(mode, store, action, key, cut):
    process = multiprocessing.get_context("spawn").Process(
        target=transition, args=(mode, store, action, key, cut)
    )
    process.start()
    process.join(30)
    if process.is_alive():
        process.kill()
        process.join()
        raise RuntimeError("writer timeout")
    if process.exitcode != (0 if cut == "clean" else EXIT):
        raise RuntimeError(f"unexpected writer exit {process.exitcode}: {mode}/{action}/{cut}")


def observe(mode, store, features, states, allowed, predictions):
    """New Node process reads from disk independently of the Python reader."""
    if mode == "bundle":
        _, parts = bundle.load(store)
    else:
        parts = [(store / "base").read_bytes()]
        parts += [(store / p).read_bytes() for p in "AB" if (store / p).exists()]
    stack = bundle.fingerprint(parts)
    state = states.get(stack, "unknown:" + stack)
    # Check the strict policy before scoring the permissive reader's observation.
    strict_state = state if stack in allowed else None
    guesses = digits.predict(parts, features)
    result = subprocess.run(
        ["node", NODE, mode, store], input=bundle.encode(features),
        capture_output=True, timeout=30, check=True,
    )
    node = json.loads(result.stdout)
    if node["stack"] != stack or node["predictions"] != guesses:
        raise RuntimeError(f"runtime disagreement on {state}")
    if predictions.setdefault(state, guesses) != guesses:
        raise RuntimeError(f"nonrepeatable predictions on {state}")
    return state, strict_state


def paired(guesses, reference, labels):
    triples = list(zip(guesses, reference, labels))
    return {
        "changed": sum(a != b for a, b, _ in triples),
        "lost": sum(a != y == b for a, b, y in triples),
        "gained": sum(a == y != b for a, b, y in triples),
    }


def score(predictions, labels):
    scores = {}
    for name, guesses in predictions.items():
        correct = sum(a == b for a, b in zip(guesses, labels))
        scores[name] = {
            "correct": correct, "accuracy": round(correct / len(labels), 6),
            "predictions_sha256": bundle.digest(bytes(guesses)),
            "vs_base": paired(guesses, predictions[BASE], labels) if BASE in predictions else None,
            "vs_full": paired(guesses, predictions[FULL], labels) if FULL in predictions else None,
        }
    return scores


TRIAL_ERRORS = (OSError, ValueError, KeyError, RuntimeError, subprocess.SubprocessError)


def trial(mode, store, action, cut, parts, evaluations, observe_store, failures):
    install = action == "install"
    start, target = (BASE, FULL) if install else (FULL, BASE)
    case = f"{mode}/{action}/{cut}"
    try:
        key = prepare(mode, store, install, parts, evaluations)
        run_child(mode, store, action, key, cut)
    except TRIAL_ERRORS as error:
        failures.append(f"{case}: writer failed ({type(error).__name__})")
        return INCOMPLETE, None, False
    try:
        seen, strict = observe_store(mode, store)
    except TRIAL_ERRORS as error:
        failures.append(f"{case}: read failed ({type(error).__name__})")
        seen = strict = None
    expected = start if cut in ("before", "middle") else target
    if mode == "loose" and cut == "middle":
        expected = "base+B" if action == "remove_A_first" else "base+A"
    if seen != expected:
        failures.append(f"{case}: expected {expected}, saw {seen}")
    if cut == "clean":
        return seen, strict, False
    try:
        run_child(mode, store, action, key, "clean")
        retried, _ = observe_store(mode, store)
    except TRIAL_ERRORS as error:
        failures.append(f"{case}: retry failed ({type(error).__name__})")
        return seen, strict, False
    if retried != target:
        failures.append(f"{case}: retry saw {retried}, expected {target}")
    return seen, strict, retried == target


def replay(root, parts, evaluations, features):
    states = {bundle.fingerprint(items): name for name, items in [
        (BASE, parts[:1]), ("base+A", parts[:2]),
        ("base+B", (parts[0], parts[2])), (FULL, parts),
    ]}
    allowed = {ev["stack"] for ev in evaluations.values() if ev["approved"]}
    report, predictions, failures = {}, {}, []

    def observe_store(mode, store):
        return observe(mode, store, features, states, allowed, predictions)

    for mode in ("loose", "bundle"):
        visible = {}
        recovered = strict_unavailable = 0
        for action in ACTIONS:
            visible[action] = {}
            for cut in CUTS:
                store = root / f"{mode}-{action}-{cut}"
                seen, strict, retried = trial(
                    mode, store, action, cut, parts, evaluations, observe_store, failures
                )
                visible[action][cut] = seen
                if cut != "clean" and seen != INCOMPLETE:
                    recovered += retried
                    strict_unavailable += strict is None
        scheduled = [row[c] for row in visible.values() for c in CUTS if c != "clean"]
        crashed = [name for name in scheduled if name != INCOMPLETE]
        approved = sum(name in evaluations for name in crashed)
        report[mode] = {
            "visible": visible, "interrupted": len(crashed),
            "incomplete_interruptions": scheduled.count(INCOMPLETE),
            "unapproved": len(crashed) - approved - crashed.count(None),
            "approved": approved, "unavailable": crashed.count(None),
            "unavailable_if_allowlisted": strict_unavailable, "target_after_retry": recovered,
        }
    return report, predictions, failures


def experiment(archive):
    fit, validation, test = digits.load(archive)
    parts = digits.train(fit)
    evaluations = {BASE: evaluation(BASE, parts[:1], validation),
                   FULL: evaluation(FULL, parts, validation)}
    result = {
        "protocol": 1, "archive_sha256": digits.ARCHIVE_SHA256,
        "train_sha256": digits.TRAIN_SHA256, "test_sha256": digits.TEST_SHA256,
        "fit_rows": len(fit), "test_rows": len(test),
        "component_sha256": [bundle.digest(p) for p in parts], "evaluation": evaluations,
        "failures": [],
    }
    if not all(ev["approved"] for ev in evaluations.values()):
        result["failures"].append("validation below 80%, skipped deployment")
        return result
    with tempfile.TemporaryDirectory(prefix=".replay-", dir=Path.cwd()) as work:
        report, predictions, failures = replay(
            Path(work), parts, evaluations, [x for x, _ in test]
        )
    result["restart"] = report
    result["failures"] = failures
    result["scores"] = score(predictions, [y for _, y in test])
    result["python_node_state_row_pairs_checked"] = len(predictions) * len(test)
    if set(predictions) != {BASE, FULL, "base+A", "base+B"}:
        failures.append("expected to score exactly the four planned states")
    elif not any(s["vs_base"]["lost"] + s["vs_base"]["gained"]
                 for name, s in result["scores"].items() if name not in evaluations):
        failures.append("no changed correctness decision versus rollback target")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="original UCI Optdigits zip file")
    parser.add_argument("--check", type=Path, help="require an exact match to saved JSON evidence")
    args = parser.parse_args()
    result = experiment(args.archive)
    print(json.dumps(result, sort_keys=True, indent=2))
    if result["failures"]:
        sys.exit("benchmark failed, see failures above")
    if args.check and json.loads(args.check.read_text(encoding="utf-8")) != result:
        sys.exit("evidence differs from the supplied reference")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, BadZipFile, subprocess.SubprocessError) as error:
        sys.exit(f"benchmark: {error}")
