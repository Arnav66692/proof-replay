"""Offline replay invariants and exit codes. All payloads are invented."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from verifier import Gate, loads, replay, verb_allowed


HERE = Path(__file__).resolve().parent
SCOPE = dict(grant="g", actor="svc", run="job", tool="move_item", target="t",
             args={"data": [1, True, None], "nested": {"tag": "ok"}})
GRANT = dict(SCOPE, limit=1)
CALL = dict(SCOPE, key="a", outcome="committed")


class ReplayTests(unittest.TestCase):
    def test_scope_failures_do_not_consume_an_approval(self):
        g = Gate([GRANT])
        for field in SCOPE:
            with self.subTest(field=field):
                changed = {**CALL, field: {} if field == "args" else "other"}
                reason = "no_grant" if field == "grant" else field + "_mismatch"
                self.assertEqual(g.check(changed), ("deny", reason))
        self.assertEqual(g.check(CALL), ("allow", "approved"))

    def test_deep_immutable_history(self):
        grants, call = deepcopy([GRANT]), deepcopy(CALL)
        g = Gate(grants)
        grants[0]["args"].clear()
        self.assertEqual(g.check(call)[0], "allow")
        call["args"].clear()
        self.assertEqual(g.restart().check(CALL), ("deny", "duplicate"))

    def test_proven_failure_permits_exact_retry(self):
        g = Gate([GRANT])
        failed = dict(CALL, outcome="failed")
        self.assertEqual(g.check(failed), ("allow", "approved"))
        self.assertEqual(g.check(failed), ("allow", "retry"))
        self.assertEqual(g.restart().check(CALL), ("allow", "retry"))
        self.assertEqual(g.check(CALL), ("allow", "retry"))
        self.assertEqual(g.check(failed), ("deny", "duplicate"))

    def test_pending_reserves_only_one_slot(self):
        g = Gate([dict(GRANT, limit=2)])
        unknown = dict(CALL, outcome="unknown")
        self.assertEqual(g.check(unknown), ("uncertain", "unknown_outcome"))
        g = g.restart()
        self.assertEqual(g.check(unknown), ("uncertain", "unresolved_key"))
        self.assertEqual(g.check(CALL), ("uncertain", "unresolved_key"))
        self.assertEqual(g.check(dict(CALL, key="b"))[0], "allow")
        self.assertEqual(g.restart().check(dict(CALL, key="c")), ("uncertain", "reserved_limit"))

    def test_keys_bound_even_when_another_grant_would_pass(self):
        for outcome in ["committed", "unknown", "failed"]:
            g = Gate([GRANT, dict(GRANT, grant="g2", actor="svc2")])
            g.check(dict(CALL, outcome=outcome))
            second = dict(CALL, grant="g2", actor="svc2")
            self.assertEqual(g.check(second), ("deny", "key_conflict"))
            self.assertEqual(g.check(dict(second, key="b"))[0], "allow")

    def test_restart_keeps_spent_budget(self):
        g = Gate([GRANT])
        g.check(CALL)
        self.assertEqual(g.restart().check(dict(CALL, key="b")), ("deny", "limit"))

    def test_number_types_and_precision(self):
        for x, y in [("false", "0"), ("0", "0.0"), ("1", "true"),
                     ("1.00000000000000000001", "1.00000000000000000002")]:
            g = Gate([dict(GRANT, args={"n": loads(x)})])
            self.assertEqual(g.check(dict(CALL, args={"n": loads(y)}))[0], "deny")

    def test_argument_structure(self):
        for args in [{"nested": {"tag": "OK"}, "data": [1, True, None]},
                     {"data": [True, 1, None], "nested": {"tag": "ok"}},
                     {"data": [1, True], "nested": {"tag": "ok"}},
                     dict(SCOPE["args"], extra=None)]:
            self.assertEqual(Gate([GRANT]).check(dict(CALL, args=args))[0], "deny")

    def test_deny_by_default(self):
        self.assertEqual(Gate([]).check(CALL), ("deny", "no_grant"))

    def test_manifest_validation(self):
        for grants in [None, "g", {}, [GRANT, GRANT], [None], [dict(GRANT, x=1)],
                       [dict(GRANT, run=" ")], [dict(GRANT, limit=True)],
                       [dict(GRANT, limit=0)], [dict(GRANT, limit=1.5)]]:
            with self.assertRaises(ValueError):
                Gate(grants)
        for m in [{"grants": [], "calls": []}, [], None]:
            with self.assertRaises(ValueError):
                replay(m, [json.dumps(CALL)])

    def test_unknown_fields_and_ambiguous_json(self):
        for row in ["", "[]", '{"event":"start"}', '{"event":"restart","run":"x"}',
                    '{"name":"one","name":"two"}', '{"k":{"x":1,"x":2}}',
                    "NaN", "Infinity", "-Infinity", '{"args":"x"}',
                    json.dumps(dict(CALL, outcome="timeout")), json.dumps(dict(CALL, key=1)),
                    json.dumps(dict(CALL, args=[])), json.dumps(dict(CALL, approved=True)),
                    json.dumps(dict(CALL, args={"value": chr(0xD800)}))]:
            with self.assertRaises(ValueError):
                replay({"grants": [GRANT]}, [row])
        for invalid in ['{"x":1,"x":2}', 'NaN', '{"x":-Infinity}', '[Infinity]']:
            with self.assertRaises(ValueError):
                loads(invalid)

    def test_verb_control(self):
        self.assertTrue(verb_allowed("never delete this", "rm"))
        self.assertFalse(verb_allowed("misplaced it", "mv"))
        self.assertTrue(verb_allowed("please call it off or cancel", "cancel_order"))
        self.assertTrue(verb_allowed("calling off this plan", "cancel_order"))
        self.assertFalse(verb_allowed("move", "unlisted"))


class CliTests(unittest.TestCase):
    @staticmethod
    def cli(log, *options, stdin=None):
        return subprocess.run(
            [sys.executable, "-B", "verifier.py", "examples/approvals.json", log,
             "--json", *options], input=stdin, capture_output=True, text=True, cwd=HERE,
            timeout=10, check=False,
        )

    def test_separate_processes_replay_full_prefix(self):
        full = (HERE / "examples/duplicate.jsonl").read_text(encoding="utf-8")
        prefix = full.splitlines()[0]
        self.assertEqual(self.cli("-", stdin=prefix).returncode, 0)
        second = self.cli("-", "--compare", "--issues-only", stdin=full)
        self.assertEqual(second.returncode, 1)
        result = json.loads(second.stdout)
        self.assertEqual(result["summary"]["effects"], 1)
        self.assertEqual(result["summary"]["verb_effects"], 2)
        self.assertEqual(result["records"], [
            dict(line=3, verdict="deny", reason="duplicate", verb="allow")
        ])
        for text in ["item-3", "Missing receipt", "worker", "queue-4"]:
            self.assertNotIn(text, second.stdout)

    def test_retry_control(self):
        result = self.cli("examples/retry.jsonl")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(json.loads(result.stdout)["records"][-1]["reason"], "retry")

    def test_unknown_effect_interval(self):
        result = self.cli("examples/unresolved.jsonl", "--compare")
        self.assertEqual(result.returncode, 1)
        s = json.loads(result.stdout)["summary"]
        self.assertEqual((s["uncertain"], s["effects"], s["max_effects"]), (3, 0, 1))
        self.assertEqual((s["verb_effects"], s["verb_max_effects"]), (2, 3))

    def test_invalid_log_returns_no_partial_success(self):
        good = (HERE / "examples/retry.jsonl").read_text(encoding="utf-8")
        for raw in ["", '{"event":"restart"}', good + 'secret-value']:
            result = self.cli("-", stdin=raw)
            self.assertEqual(result.returncode, 2)
            self.assertFalse(result.stdout)
            self.assertIn("error", json.loads(result.stderr))
            self.assertNotIn("secret-value", result.stderr)

    def test_missing_log_redacts_file_name(self):
        result = self.cli("absent-log")
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("absent-log", result.stderr)


if __name__ == "__main__":
    unittest.main()
