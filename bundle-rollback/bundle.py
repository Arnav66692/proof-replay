"""Package and switch small, locally evaluated model stacks on a POSIX filesystem."""

import argparse
import base64
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile


def encode(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("expected a lowercase SHA-256 identifier")
    return value


def fingerprint(parts):
    return digest(encode([digest(data) for data in parts]))


def fields(obj, expected):
    if type(obj) is not dict or obj.keys() != set(expected.split()):
        raise ValueError(f"expected exactly these fields: {expected}")


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON key")
    return obj


def parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def unpack(value):
    if type(value) is not str or not value:
        raise ValueError("expected a nonempty base64 component")
    data = base64.b64decode(value, validate=True)
    if base64.b64encode(data).decode("ascii") != value:
        raise ValueError("non-canonical base64 component")
    return data


def verify(release):
    fields(release, "version base patches evaluation previous")
    if type(release["version"]) is not int or release["version"] != 1:
        raise ValueError("unknown release version")
    if release["previous"] is not None:
        identifier(release["previous"])
    parts = [unpack(release["base"])]
    hashes = [digest(parts[0])]
    if type(release["patches"]) is not list:
        raise ValueError("expected an ordered list of patches")
    for i, patch in enumerate(release["patches"], 1):
        fields(patch, "parent data")
        if patch["parent"] != digest(encode(hashes)):
            raise ValueError(f"patch {i} has the wrong parent or a missing dependency")
        parts.append(unpack(patch["data"]))
        hashes.append(digest(parts[-1]))
    evaluation = release["evaluation"]
    fields(evaluation, "id approved stack metrics")
    if evaluation["stack"] != digest(encode(hashes)):
        raise ValueError("evaluation does not cover these bytes in this order")
    if evaluation["approved"] is not True:
        raise ValueError("release denied by evaluation")
    if type(evaluation["id"]) is not str or not evaluation["id"].strip():
        raise ValueError("missing evaluation ID")
    if type(evaluation["metrics"]) is not dict:
        raise ValueError("expected a metrics object")
    return tuple(parts)


def publish(path, data):
    """The only visibility boundary is the rename within the same directory."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".pending-")
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        os.replace(name, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(name).unlink(missing_ok=True)


@contextlib.contextmanager
def writer(store):
    with (store / ".lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def head(store):
    raw = (store / "HEAD").read_bytes()
    if len(raw) != 65 or not raw.endswith(b"\n"):
        raise ValueError("invalid HEAD")
    return identifier(raw[:-1].decode("ascii"))


def current_or_empty(store):
    try:
        return head(store)
    except FileNotFoundError:
        return None


def read(store, key):
    data = (store / "releases" / identifier(key)).read_bytes()
    if digest(data) != key:
        raise ValueError(f"release {key} failed integrity check")
    release = parse(data)
    parts = verify(release)
    if encode(release) != data:
        raise ValueError("non-canonical release encoding")
    return release, parts


def load(store):
    """Read HEAD once. Return verified metadata and the exact immutable input bytes."""
    return read(Path(store), head(Path(store)))


def pack(store, base, patches, evaluation):
    """Stage bytes with their declared dependencies and the current rollback target."""
    def b64(data):
        return base64.b64encode(data).decode("ascii")

    (store / "releases").mkdir(mode=0o700, parents=True, exist_ok=True)
    with writer(store):
        previous = current_or_empty(store)
        if previous is not None:
            read(store, previous)
        release = {
            "version": 1, "previous": previous, "base": b64(base),
            "patches": [{"parent": parent, "data": b64(data)} for parent, data in patches],
            "evaluation": evaluation,
        }
        verify(release)
        data = encode(release)
        key = digest(data)
        path = store / "releases" / key
        if not path.exists():
            publish(path, data)
        read(store, key)
        return key


def activate(store, key):
    with writer(store):
        release, _ = read(store, key)
        current = current_or_empty(store)
        if current == key:
            return key
        if release["previous"] != current:
            raise ValueError("stale rollback target, package against the active release")
        if current is not None:
            read(store, current)
        publish(store / "HEAD", (key + "\n").encode())
        return key


def rollback(store, expected):
    """A retry after an unacknowledged commit must never skip another version."""
    with writer(store):
        current = head(store)
        release, _ = read(store, expected)
        previous = release["previous"]
        if previous is None:
            raise ValueError("no previous release")
        if current not in (expected, previous):
            raise ValueError("unexpected active release")
        read(store, previous)
        if current == previous:
            return previous
        publish(store / "HEAD", (previous + "\n").encode())
        return previous


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    fp = commands.add_parser("fingerprint", help="identify the bytes used for evaluation")
    fp.add_argument("files", type=Path, nargs="+", metavar="FILE")
    for name, help_text in [
        ("pack", "stage an approved bundle without activating"),
        ("activate", "atomically switch to a staged release"),
        ("show", "verify and describe the active or specified release"),
        ("read", "write the verified active release to stdout as JSON"),
        ("rollback", "return to the verified predecessor"),
    ]:
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("store", type=Path)
        if name == "pack":
            cmd.add_argument("base", type=Path)
            cmd.add_argument("evaluation", type=Path)
            cmd.add_argument("--patch", nargs=2, action="append", default=[], metavar=("PARENT", "FILE"))
        if name == "show":
            cmd.add_argument("release", nargs="?", help="staged or historical release ID")
        if name in ("activate", "rollback"):
            cmd.add_argument("release", help="target ID for activation, source ID for rollback")
    args = parser.parse_args()
    if args.action == "fingerprint":
        print(fingerprint([path.read_bytes() for path in args.files]))
    elif args.action == "pack":
        patches = [(parent, Path(path).read_bytes()) for parent, path in args.patch]
        print(pack(args.store, args.base.read_bytes(), patches, parse(args.evaluation.read_bytes())))
    elif args.action == "activate":
        print(activate(args.store, args.release))
    elif args.action == "rollback":
        print(rollback(args.store, args.release))
    elif args.action == "read":
        release, _ = load(args.store)
        sys.stdout.buffer.write(encode(release))
    else:
        key = head(args.store) if args.release is None else args.release
        release, parts = read(args.store, key)
        print(json.dumps({"release": key, "previous": release["previous"],
                          "components": [digest(data) for data in parts],
                          "evaluation": release["evaluation"]}, indent=2, allow_nan=False))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"bundle: {exc}")
