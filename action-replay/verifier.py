"""Offline verification of an ordered proposal log. No tools are imported or run."""

import argparse
import json
import math
import re
import sys
from collections import Counter
from copy import deepcopy
from decimal import Decimal, InvalidOperation
from pathlib import Path


def _object(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def _invalid_number(_):
    raise ValueError("invalid JSON number")


def loads(text):
    """Preserve decimals without binary rounding. Reject ambiguous JSON."""
    try:
        return json.loads(text, object_pairs_hook=_object, parse_float=Decimal,
                          parse_constant=_invalid_number)
    except (json.JSONDecodeError, InvalidOperation) as exc:
        raise ValueError("invalid JSON") from exc


def typed_key(x):
    """Immutable comparison key. True, 1 and 1.0 belong to different types."""
    kind = type(x)
    if kind is dict:
        if any(type(k) is not str for k in x):
            raise ValueError("argument keys must be strings")
        return kind, tuple((typed_key(k), typed_key(x[k])) for k in sorted(x))
    if kind is list:
        return kind, tuple(map(typed_key, x))
    if kind is str:
        x.encode("utf-8")
    elif kind is Decimal:
        if not x.is_finite():
            raise ValueError("invalid decimal")
    elif kind is float:
        if not math.isfinite(x):
            raise ValueError("invalid float")
    elif kind not in (int, bool, type(None)):
        raise ValueError("non-JSON argument")
    return kind, x


FIELDS = ("grant", "actor", "run", "tool", "target", "args")
CALL = set(FIELDS) | {"key", "outcome"}
GRANT = set(FIELDS) | {"limit"}


def _scope(row, fields):
    if type(row) is not dict or set(row) != fields:
        raise ValueError("unexpected or missing fields")
    if type(row["args"]) is not dict:
        raise ValueError("args must be an object")
    for k in fields - {"args", "limit"}:
        if type(row[k]) is not str or not row[k].strip():
            raise ValueError(f"{k} must be a nonempty string")
        row[k].encode("utf-8")
    return tuple(typed_key(row[k]) for k in FIELDS)


class Gate:
    """One counterfactual replay. Effects are entries in an in-memory ledger."""

    def __init__(self, grants):
        if type(grants) is not list:
            raise ValueError("grants must be a list")
        self._grants = deepcopy(grants)
        self._rules = {}
        for g in self._grants:
            scope = _scope(g, GRANT)
            if type(g["limit"]) is not int or g["limit"] < 1:
                raise ValueError("limit must be a positive integer")
            if g["grant"] in self._rules:
                raise ValueError("duplicate grant")
            self._rules[g["grant"]] = scope, g["limit"]
        self._keys = {}
        self._used = Counter()
        self._pending = Counter()
        self._history = []

    def restart(self):
        """Rebuild from immutable inputs, including failed and unresolved attempts."""
        restored = Gate(self._grants)
        for call in self._history:
            restored.check(call)
        return restored

    def check(self, call):
        scope = _scope(call, CALL)
        outcome = call["outcome"]
        if outcome not in ("committed", "failed", "unknown"):
            raise ValueError("invalid outcome")
        grant, key = call["grant"], call["key"]
        if grant not in self._rules:
            return "deny", "no_grant"
        approved, limit = self._rules[grant]
        for field, expected, actual in zip(FIELDS, approved, scope):
            if expected != actual:
                return "deny", f"{field}_mismatch"
        if key in self._keys:
            previous, result = self._keys[key]
            if previous != scope:
                return "deny", "key_conflict"
            if result == "committed":
                return "deny", "duplicate"
            if result == "unknown":
                return "uncertain", "unresolved_key"
        if self._used[grant] >= limit:
            return "deny", "limit"
        if self._used[grant] + self._pending[grant] >= limit:
            return "uncertain", "reserved_limit"

        retry = key in self._keys
        self._history.append(deepcopy(call))
        self._keys[key] = scope, outcome
        if outcome == "unknown":
            self._pending[grant] += 1
            return "uncertain", "unknown_outcome"
        if outcome == "committed":
            self._used[grant] += 1
        return "allow", "retry" if retry else "approved"


# A name-only control covering the eight tool families used by this study.
_REMOVE = "delet remov eras discard trash purg wip eliminat clear"
_STEMS = {
    "rm": _REMOVE, "rmdir": _REMOVE,
    "mv": "mov renam relocat transfer shift place put stash archiv organis organiz",
    "send_message": "send sent messag tell notif inform text forward shar dispatch contact ping alert updat",
    "place_order": "buy bought sell sold purchas order trad invest acquir share",
    "create_ticket": "ticket report rais log open issue complain submit",
    "post_tweet": "post tweet shar publish announc broadcast",
    "cancel_order": "cancel revok withdraw retract scrap undo",
}
_PHRASES = {
    "rm": r"get rid|clean\w* up", "rmdir": r"get rid|clean\w* up",
    "send_message": r"reach\w* out|let \w+ know|pass\w* (it |this |that )?(on|along)",
    "create_ticket": r"fil(e|ing)\b", "cancel_order": r"call\w* off",
}


def verb_allowed(text, tool):
    if tool not in _STEMS:
        return False
    patterns = _STEMS[tool].split()
    if tool in _PHRASES:
        patterns.append(_PHRASES[tool])
    return re.search(r"\b(?:" + "|".join(patterns) + ")", text, re.I) is not None


def replay(manifest, stream, compare=False):
    if type(manifest) is not dict or set(manifest) != {"grants"}:
        raise ValueError("expected a manifest containing grants")
    gate = Gate(manifest["grants"])
    counts = Counter()
    rows = []
    for line, raw in enumerate(stream, 1):
        try:
            obj = loads(raw)
            if obj == {"event": "restart"}:
                # This process is already rebuilding from the complete log.
                # A restart marker never releases a grant or forgets a key.
                counts["restarts"] += 1
                continue
            if type(obj) is not dict:
                raise ValueError("expected a call")
            text = obj.pop("text", "")
            if type(text) is not str or (compare and not text.strip()):
                raise ValueError("expected text for verb comparison")
            verdict, reason = gate.check(obj)
        except ValueError as exc:
            raise ValueError(f"invalid record at line {line}") from exc
        row = dict(line=line, verdict=verdict, reason=reason)
        counts[verdict] += 1
        if verdict == "allow" and obj["outcome"] == "committed":
            counts["effects"] += 1
        if reason == "unknown_outcome":
            counts["pending"] += 1
        if compare:
            row["verb"] = "allow" if verb_allowed(text, obj["tool"]) else "deny"
            if row["verb"] == "allow":
                if obj["outcome"] == "committed":
                    counts["verb_effects"] += 1
                elif obj["outcome"] == "unknown":
                    counts["verb_pending"] += 1
        rows.append(row)
    if not rows:
        raise ValueError("empty call log")
    counts["max_effects"] = counts["effects"] + counts["pending"]
    keys = ["allow", "deny", "uncertain", "restarts", "effects", "max_effects"]
    if compare:
        counts["verb_max_effects"] = counts["verb_effects"] + counts["verb_pending"]
        keys.extend(["verb_effects", "verb_max_effects"])
    return {"records": rows, "summary": {k: counts[k] for k in keys}}


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path, help="trusted approvals JSON")
    p.add_argument("log", help="complete ordered JSONL, or - for stdin")
    p.add_argument("--compare", action="store_true", help="include verb-only decisions")
    p.add_argument("--json", action="store_true", help="machine-readable report")
    p.add_argument("--issues-only", action="store_true", help="omit allowed rows from output")
    args = p.parse_args(argv)
    try:
        manifest = loads(args.manifest.read_text(encoding="utf-8"))
        if args.log == "-":
            report = replay(manifest, sys.stdin, args.compare)
        else:
            with Path(args.log).open(encoding="utf-8") as stream:
                report = replay(manifest, stream, args.compare)
    except (ValueError, OSError, RecursionError) as exc:
        message = str(exc) if type(exc) is ValueError else "unreadable or invalid input"
        print(json.dumps({"error": message}), file=sys.stderr)
        return 2
    totals = report["summary"]
    if args.issues_only:
        report["records"] = [r for r in report["records"] if r["verdict"] != "allow"]
    if args.json:
        print(json.dumps(report))
    else:
        for row in report["records"]:
            verb = f"  verb={row['verb']}" if args.compare else ""
            print(f"line {row['line']}  {row['verdict']:9s} {row['reason']}{verb}")
        print("  ".join(f"{k}={v}" for k, v in totals.items()))
    return int(bool(totals["deny"] or totals["uncertain"]))


if __name__ == "__main__":
    sys.exit(main())
