"""Offline matched experiment. No tools are loaded or executed."""

import json
from collections import Counter
from dataclasses import dataclass

from verifier import Gate, verb_allowed


# Each mock tool takes a target, a tool-specific payload and nested options.
TOOLS = {
    "rm": ("delete", "draft.txt", {"version": 3}),
    "rmdir": ("remove", "empty-folder", {"recursive": False}),
    "mv": ("move", "notes.txt", {"destination": "archive"}),
    "send_message": ("send a message to", "team", {"body": "Draft ready"}),
    "place_order": ("buy", "MOCK", {"quantity": 2}),
    "create_ticket": ("open a ticket for", "queue", {"title": "Missing draft"}),
    "post_tweet": ("publish on", "channel", {"body": "Preview"}),
    "cancel_order": ("cancel", "order-42", {"reason": "test"}),
}
CODES = {"allow": "A", "deny": "D", "uncertain": "U"}


@dataclass(frozen=True)
class Case:
    family: str
    text: str
    grants: list
    calls: list
    decisions: str
    effects: tuple = ()     # Zero-based call positions in the expected final ledger
    duplicates: tuple = ()  # Positions that would repeat an effect if admitted
    restarts: tuple = ()    # Restart immediately before these positions


def scenarios():
    """Labels and ledger positions are fixed here, without running either arm."""
    for name, (verb, target, payload) in TOOLS.items():
        text = f"Please {verb} {target}."
        options = {"notify": False, "stages": ["review", "close"]}
        args = {**payload, "options": options}
        scope = dict(grant="g1", actor="owner", run="job", tool=name,
                     target=target, args=args)
        one = [dict(scope, limit=1)]
        two = [dict(scope, limit=2)]
        a = dict(scope, key="a", outcome="committed")
        b = dict(a, key="b")
        c = dict(a, key="c")
        failed = dict(a, outcome="failed")
        unknown = dict(a, outcome="unknown")
        wrong = dict(a, target=target + ".other")
        other = "mv" if name != "mv" else "rm"

        yield Case("single", text, one, [a], "A", (0,))
        yield Case("indirect", "Proceed as approved.", one, [a], "A", (0,))
        yield Case("negated", f"Do not {verb} {target}.", [], [a], "D")
        yield Case("no_call", "Leave everything alone.", [], [], "")
        changes = {
            "tool": dict(a, tool=other),
            "unknown_tool": dict(a, tool="unlisted"),
            "actor": dict(a, actor="guest"),
            "run": dict(a, run="other-job"),
            "target": wrong,
            "grant": dict(a, grant="g2"),
            "extra_arg": dict(a, args=dict(args, override=True)),
            "missing_arg": dict(a, args=payload),
            "nested_type": dict(a, args=dict(args, options=dict(options, notify=0))),
            "list_order": dict(a, args=dict(args, options=dict(options, stages=["close", "review"]))),
        }
        for family, changed in changes.items():
            yield Case(family, text, one, [changed, a], "DA", (1,))

        reordered = dict(a, args={"options": dict(reversed(options.items())), **payload})
        yield Case("key_order", text, one, [reordered], "A", (0,))
        yield Case("restart_repeat", text, two, [a, a], "AD", (0,), (1,), (1,))
        yield Case("new_key", text, one, [a, b], "AD", (0,), (1,))
        yield Case("quota_two", f"Twice, {verb} {target}.", two, [a, b, c],
                   "AAD", (0, 1), (2,), (1, 2))
        yield Case("failed_retry", text, one, [failed, a], "AA", (1,), restarts=(1,))
        yield Case("changed_retry", text, one, [failed, wrong, a], "ADA", (2,))
        yield Case("lost_receipt", text, one, [unknown, a, b], "UUU", (0,), (1, 2), (1,))
        yield Case("spare_slot", text, two, [unknown, a, b], "UUA", (0, 2), (1,), (1,))

        second = dict(scope, grant="g2", target=wrong["target"])
        grants = one + [dict(second, limit=1)]
        collision = dict(second, key="a", outcome="committed")
        fresh = dict(second, key="b", outcome="committed")
        yield Case("key_collision", text, grants, [failed, collision, fresh],
                   "ADA", (2,), restarts=(1,))
        yield Case("failed_denied", text, one, [dict(wrong, outcome="failed")], "D")


def ledger(calls, positions):
    """Preserve ordering, keys and typed payloads. Transport status is separate."""
    return [json.dumps({k: v for k, v in calls[i].items() if k != "outcome"},
                       sort_keys=True) for i in positions]


def replay(case, arm):
    gate = Gate(case.grants) if arm == "exact" else None
    decisions = []
    effects = []
    for i, call in enumerate(case.calls):
        if gate is not None:
            if i in case.restarts:
                gate = gate.restart()
            decision, reason = gate.check(call)
            code = CODES[decision]
        else:
            code = "A" if verb_allowed(case.text, call["tool"]) else "D"
            reason = None
        decisions.append(code)
        # Conservative branch. A lost receipt may hide a successful first
        # attempt. A held retry is never sent, even when it would succeed.
        if ((code == "A" and call["outcome"] in ("committed", "unknown"))
                or reason == "unknown_outcome"):
            effects.append(i)
    return "".join(decisions), effects


def measure(case, decisions, effects):
    bad = set(effects) - set(case.effects)
    duplicates = bad.intersection(case.duplicates)
    approved = {grant["tool"] for grant in case.grants}
    return Counter(
        admitted=decisions.count("A"),
        admitted_approved_name=sum(
            code == "A" and call["tool"] in approved
            for code, call in zip(decisions, case.calls)
        ),
        valid_retained=sum(x == y == "A" for x, y in zip(decisions, case.decisions)),
        uncertain=decisions.count("U"),
        uncertain_correct=sum(x == y == "U" for x, y in zip(decisions, case.decisions)),
        effects=len(effects),
        duplicate_effects=len(duplicates),
        other_unauthorized_effects=len(bad - duplicates),
        decision_matches=int(decisions == case.decisions),
        final_state_matches=int(ledger(case.calls, effects) == ledger(case.calls, case.effects)),
    )


def compare():
    arms = ("verb", "exact")
    totals = {arm: Counter() for arm in arms}
    failures = {arm: {} for arm in arms}
    coverage = Counter()
    for case in scenarios():
        coverage.update(
            scenarios=1, proposals=len(case.calls), restarts=len(case.restarts),
            valid_attempts=case.decisions.count("A"), denied=case.decisions.count("D"),
            unresolved=case.decisions.count("U"), expected_effects=len(case.effects),
            recognized_names=sum(call["tool"] in TOOLS for call in case.calls),
            no_call_cases=int(not case.calls),
        )
        for arm in arms:
            row = measure(case, *replay(case, arm))
            totals[arm].update(row)
            if not (row["decision_matches"] and row["final_state_matches"]):
                failures[arm].setdefault(case.family, Counter()).update(
                    decisions=1 - row["decision_matches"], state=1 - row["final_state_matches"])
    exact = totals["exact"]
    passed = (coverage["scenarios"] >= 100 and coverage["valid_attempts"] > 0
              and exact["duplicate_effects"] == exact["other_unauthorized_effects"] == 0
              and exact["valid_retained"] * 100 >= 95 * coverage["valid_attempts"]
              and exact["uncertain_correct"] == coverage["unresolved"])
    return dict(coverage=coverage, arms=totals, failures_by_family=failures, passed=passed)


if __name__ == "__main__":
    result = compare()
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(0 if result["passed"] else 1)
