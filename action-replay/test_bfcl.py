"""All cases here are synthetic. No benchmark files required."""

import hashlib
import io
import json
import unittest
from unittest.mock import Mock

from bfcl import approvals, parse_step, read_split, replay_split


def tagged(name, args):
    return "<tool_call>" + json.dumps({"name": name, "arguments": args}) + "</tool_call>"


class ArchiveTests(unittest.TestCase):
    def test_prompt_grants(self):
        cases = [
            ("Move 'a.txt' into a new folder 'old'", "mv", {"source": "a.txt", "destination": "old"}),
            ('Rename "a" to "b"', "mv", {"source": "a", "destination": "b"}),
            ("Remove the file 'a'", "rm", {"file_name": "a"}),
            ("Delete 'old' directory", "rmdir", {"dir_name": "old"}),
        ]
        for prompt, name, args in cases:
            grant, = approvals(prompt, "run")
            self.assertEqual((grant["tool"], grant["args"], grant["limit"]), (name, args, 1))

    def test_no_unquoted_or_ambiguous_grants(self):
        for prompt in ("", "Move 'a' to b", "Do not delete 'a'", "Remove 'a' and remove 'b'",
                       "Rename '../a' to 'b'", "Transfer 'a' to 'b' but keep a copy"):
            self.assertEqual(approvals(prompt, "r"), [])

    def test_ignore_reasoning(self):
        hidden = tagged("rm", {"file_name": "hidden"})
        visible = tagged("rm", {"file_name": "file"})
        kind, calls = parse_step("<think>" + hidden + "</think>" + visible, True)
        self.assertEqual((kind, calls), ("call_steps", [("rm", {"file_name": "file"})]))
        self.assertEqual(parse_step("<think>" + hidden, True), ("incomplete_thought_steps", []))

    def test_malformed_steps_excluded_atomically(self):
        for step, local in [
            ([{"rm": "{}"}, {"rm": '{"file_name":"a","file_name":"b"}'}], False),
            ([{"mv": "{}", "rm": "{}"}], False),
            (tagged("rm", {}) + "<tool_call>", True),
            (tagged("rm", []) + tagged("mv", {}), True),
        ]:
            with self.assertRaises(ValueError):
                parse_step(step, local)

    def test_tag_like_text_in_arguments_is_literal(self):
        args = {"file_name": "a<think>x</think>"}
        for local in (True, False):
            step = " <think>thought</think>" + tagged("rm", args)
            self.assertEqual(parse_step(step, local), ("call_steps", [("rm", args)]))

    def test_public_and_caller_pair_same_proposals(self):
        turns = {"x": [[{"role": "user", "content": "Delete 'a'"}], []], "y": [[]]}
        calls = [("rm", {"file_name": name}) for name in ("b", "a", "a")]
        calls += [("rm", {}), ("read", {})]
        public = [[{tool: json.dumps(args)} for tool, args in calls]]
        local = ["".join(tagged(*call) for call in calls)]
        for step, is_local in ((public, False), (local, True), (local, False)):
            summary = replay_split(turns, {"x": [step], "y": "error"}, is_local)
            for key, count in {
                "conversations": 2, "result_errors": 1, "prompt_turns": 3, "missing_turns": 2,
                "parsed_calls": 5, "other_tools": 1, "invalid_target": 1, "paired": 3,
                "verb_allow": 3, "exact_allow": 1, "repeat_proposals": 1,
                "reason_target_mismatch": 1, "reason_limit": 1, "verb_only": 2, "both_allow": 1,
            }.items():
                self.assertEqual(summary[key], count, key)

    def test_turn_boundary_and_distinct_types(self):
        turns = {"x": [[{"role": "user", "content": "Remove 'a'"}], []]}
        public = [[{"rm": '{"file_name":"a"}'}]]
        extra = [[{"rm": '{"file_name":"a","x":1.0}'}, {"rm": '{"file_name":"a","x":"1.0"}'}]]
        summary = replay_split(turns, {"x": [public, public + extra]}, False)
        self.assertEqual(summary["exact_allow"], 1)
        self.assertEqual(summary["reason_no_grant"], 3)
        self.assertEqual(summary["repeat_proposals"], 0)

    def test_id_coverage_and_digest(self):
        lines = [json.dumps({"id": f"multi_turn_base_{i}", "question": []}).encode() + b"\n"
                 for i in range(200)]
        source = Mock()
        payload = b"".join(reversed(lines))
        source.open.return_value = io.BytesIO(payload)
        rows, digest = read_split(source, "base", "question")
        self.assertEqual(len(rows), 200)
        self.assertEqual(digest, hashlib.sha256(payload).hexdigest())
        for bad in (lines[:-1], lines[:-1] + lines[:1], lines + [b"{}\n"]):
            source.open.return_value = io.BytesIO(b"".join(bad))
            with self.assertRaises(ValueError):
                read_split(source, "base", "question")
