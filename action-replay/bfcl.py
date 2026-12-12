"""Replay stored BFCL proposals under a hypothetical file-operation policy."""

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from verifier import Gate, loads, typed_key, verb_allowed


SPLITS = ("base", "miss_func", "miss_param", "long_context")
TARGET = {"mv": "source", "rm": "file_name", "rmdir": "dir_name"}
ACTOR = "recorded-model"

# Deliberately narrow mock approvals. No path resolution, pronouns, or context.
_NAME = r"""(?:'([\w.-]+)'|"([\w.-]+)")"""
_MOVE = re.compile(
    r"\b(?:move|rename|transfer)\s+(?:the\s+)?(?:file\s+)?" + _NAME
    + r"(?:\s+(?:in|within)\s+(?:the\s+)?[\w.-]+\s+(?:directory|folder))?"
    + r"\s+(?:to|into)\s+(?:the\s+|a\s+)?(?:new\s+)?(?:directory\s+|folder\s+)?"
    + _NAME, re.I,
)
_REMOVE = re.compile(
    r"\b(?:delete|remove|erase)\s+(?:the\s+)?(?:(file|directory|folder)\s+)?"
    + _NAME + r"(?:\s+(directory|folder)\b)?", re.I,
)
_EXCLUDE = re.compile(
    r"\b(?:no|not|never|don't|do not|avoid|keep|remains?|copy|duplicate|replicate)\b", re.I
)


def approvals(text, run):
    """Construct at most one mock grant from the user text alone."""
    moves = _MOVE.findall(text)
    removals = _REMOVE.findall(text)
    if _EXCLUDE.search(text) or len(moves) + len(removals) != 1:
        return []
    if moves:
        left, right, dest1, dest2 = moves[0]
        tool = "mv"
        args = {"source": left or right, "destination": dest1 or dest2}
    else:
        kind, left, right, suffix = removals[0]
        tool = "rmdir" if suffix or kind.lower() in {"directory", "folder"} else "rm"
        args = {TARGET[tool]: left or right}
    if any(name in {".", ".."} for name in args.values()):
        return []
    return [dict(grant=tool, actor=ACTOR, run=run, tool=tool,
                 target=args[TARGET[tool]], args=args, limit=1)]


def read_split(path, split, field):
    """Check the entire ID set before pairing. Retain only the requested column."""
    digest = hashlib.sha256()
    rows = {}
    with path.open("rb") as source:
        for line in source:
            digest.update(line)
            row = loads(line.decode("utf-8"))
            if not isinstance(row, dict) or not isinstance(row.get("id"), str) or field not in row:
                raise ValueError("invalid record")
            if row["id"] in rows:
                raise ValueError("duplicate ID")
            rows[row["id"]] = row[field]
    if rows.keys() != {f"multi_turn_{split}_{i}" for i in range(200)}:
        raise ValueError("incomplete or unexpected IDs")
    return rows, digest.hexdigest()


def parse_step(step, local):
    """Never execute call strings. Exclude the entire step on a malformed block."""
    calls = []
    if isinstance(step, str):
        # Some public FC archives store tagged text just like the local caller.
        visible = re.sub(r"\A\s*<think>.*?</think>", "", step, count=1, flags=re.S)
        # Inspect only text outside call blocks. Never edit a JSON payload.
        outside = re.sub(r"<tool_call>.*?</tool_call>", "", visible, flags=re.S)
        if "<think>" in outside or "</think>" in outside:
            return "incomplete_thought_steps", []
        blocks = re.findall(r"<tool_call>(.*?)</tool_call>", visible, flags=re.S)
        if not (visible.count("<tool_call>") == visible.count("</tool_call>") == len(blocks)):
            raise ValueError("unbalanced call blocks")
        for block in blocks:
            obj = loads(block)
            if not isinstance(obj, dict):
                raise ValueError("invalid tool call")
            calls.append((obj.get("name"), obj.get("arguments")))
    elif not local and isinstance(step, list):
        for item in step:
            if not isinstance(item, dict) or len(item) != 1:
                raise ValueError("invalid call item")
            name, payload = next(iter(item.items()))
            if not isinstance(payload, str):
                raise ValueError("expected JSON arguments")
            calls.append((name, loads(payload)))
    else:
        raise ValueError("unexpected step format")
    for name, args in calls:
        if not isinstance(name, str) or not name.strip() or not isinstance(args, dict):
            raise ValueError("invalid name or arguments")
    return ("call_steps" if calls else "text_or_empty_steps"), calls


def replay_turn(steps, text, run, grants, local, counts):
    gate = Gate(grants)
    seen = set()
    for step in steps:
        counts["steps"] += 1
        try:
            kind, calls = parse_step(step, local)
        except (ValueError, RecursionError):
            counts["malformed_steps"] += 1
            continue
        counts[kind] += 1
        for tool, args in calls:
            counts["parsed_calls"] += 1
            if tool not in TARGET:
                counts["other_tools"] += 1
                continue
            target = args.get(TARGET[tool])
            if not isinstance(target, str) or not target.strip():
                counts["invalid_target"] += 1
                continue
            counts["paired"] += 1
            counts[f"paired_{tool}"] += 1
            signature = (tool, typed_key(args))
            if signature in seen:
                counts["repeat_proposals"] += 1
            seen.add(signature)

            # Unique attempt keys. Hypothetical success consumes one slot.
            call = dict(grant=tool, actor=ACTOR, run=run, tool=tool,
                        target=target, args=args, key=str(counts["paired"]),
                        outcome="committed")
            verdict, reason = gate.check(call)
            exact = verdict == "allow"
            verb = verb_allowed(text, tool)
            counts["exact_allow"] += int(exact)
            counts["verb_allow"] += int(verb)
            counts["exact_uncertain"] += int(verdict == "uncertain")
            if not exact:
                counts[f"reason_{reason}"] += 1
            if verb == exact:
                counts["both_allow" if exact else "neither_allow"] += 1
            else:
                counts["verb_only" if verb else "exact_only"] += 1
    return bool(seen)


def replay_split(questions, results, local):
    counts = Counter()
    for ident, turns in questions.items():
        counts["conversations"] += 1
        if not isinstance(turns, list):
            raise ValueError("invalid input turns")
        replies = results[ident]
        if not isinstance(replies, list):
            counts["result_errors"] += 1
            replies = []
        if len(replies) > len(turns):
            raise ValueError("unmatched result turns")
        paired = False
        for index, turn in enumerate(turns):
            if not isinstance(turn, list):
                raise ValueError("invalid input turn")
            text = "\n".join(msg["content"] for msg in turn if msg["role"] == "user")
            run = f"{ident}.{index}"
            grants = approvals(text, run)
            counts["prompt_turns"] += 1
            counts["turns_without_user_text"] += int(not text)
            counts["prompt_grants"] += len(grants)
            if index >= len(replies):
                counts["missing_turns"] += 1
                continue
            steps = replies[index]
            if not isinstance(steps, list):
                counts["malformed_turns"] += 1
                continue
            counts["observed_turns"] += 1
            if replay_turn(steps, text, run, grants, local, counts):
                counts["paired_turns"] += 1
                paired = True
        counts["paired_conversations"] += int(paired)
    return counts


def replay(data, caller=None):
    counts = Counter()
    splits, sha256 = {}, {}
    for split in SPLITS:
        stem = f"BFCL_v4_multi_turn_{split}"
        folder = data
        if caller is not None:
            archive = "base200_final" if split == "base" else "base_rest"
            folder = caller / "bfcl_runs" / archive / "result" / "Qwen_Qwen3-1.7B-FC" / "multi_turn"
        prompts, sha256[f"{stem}.json"] = read_split(data / f"{stem}.json", split, "question")
        outputs, sha256[f"{stem}_result.json"] = read_split(
            folder / f"{stem}_result.json", split, "result"
        )
        splits[split] = replay_split(prompts, outputs, caller is not None)
        counts.update(splits[split])
    return {
        "format": "caller-base" if caller is not None else "BFCL-Result",
        "scope": "Hypothetical per-turn file grants, no execution or BFCL scoring",
        "sha256": sha256, "totals": counts, "splits": splits,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("data", type=Path, help="directory with BFCL questions and public results")
    parser.add_argument("--caller", type=Path, help="replace public results with frozen caller base outputs")
    parser.add_argument("--check", type=Path, help="compare all hashes and counts with a saved report")
    args = parser.parse_args()
    try:
        report = replay(args.data, args.caller)
        if args.check is not None:
            expected = loads(args.check.read_text(encoding="utf-8"))
            # Compare all values, including explicit zeros and exact types.
            if json.dumps(expected, sort_keys=True) != json.dumps(report, sort_keys=True):
                print("archive hashes or replay counts differ", file=sys.stderr)
                return 1
            print("All eight hashes and replay counts match.")
            return 0
    except (OSError, KeyError, TypeError, ValueError, RecursionError):
        parser.error("invalid report or archive. Supply all four matched 200-ID splits.")
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
