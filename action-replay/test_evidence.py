"""The release contains aggregate receipts only. Check their internal consistency."""

import json
import unittest
from collections import Counter
from pathlib import Path

from bfcl import SPLITS
from paired import compare


EVIDENCE = Path(__file__).resolve().parent / "evidence"


def read(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


class EvidenceTests(unittest.TestCase):
    def test_frozen_paired_report(self):
        self.assertEqual(json.dumps(read("paired.json"), sort_keys=True),
                         json.dumps(compare(), sort_keys=True))

    def test_archive_accounting(self):
        inputs = []
        for name in ("bfcl-public.json", "bfcl-sensitivity.json", "caller-base.json"):
            receipt = read(name)
            self.assertEqual(set(receipt["splits"]), set(SPLITS))
            self.assertEqual(len(receipt["sha256"]), 8)
            for digest in receipt["sha256"].values():
                self.assertRegex(digest, r"^[a-f0-9]{64}$")
            inputs.append({k: v for k, v in receipt["sha256"].items()
                           if not k.endswith("_result.json")})
            combined = Counter()
            for split, data in receipt["splits"].items():
                with self.subTest(archive=name, split=split):
                    c = Counter(data)
                    self.assertEqual(c["conversations"], 200)
                    self.assertEqual(c["observed_turns"] + c["missing_turns"] + c["malformed_turns"],
                                     c["prompt_turns"])
                    self.assertEqual(c["steps"], c["call_steps"] + c["text_or_empty_steps"]
                                     + c["malformed_steps"] + c["incomplete_thought_steps"])
                    self.assertEqual(c["parsed_calls"], c["other_tools"] + c["paired"]
                                     + c["invalid_target"])
                    self.assertEqual(c["paired"], c["paired_rm"] + c["paired_rmdir"] + c["paired_mv"])
                    self.assertEqual(c["paired"], c["both_allow"] + c["neither_allow"]
                                     + c["verb_only"] + c["exact_only"])
                    self.assertEqual(c["verb_allow"], c["both_allow"] + c["verb_only"])
                    self.assertEqual(c["exact_allow"], c["both_allow"] + c["exact_only"])
                    self.assertEqual(c["paired"] - c["exact_allow"],
                                     sum(v for k, v in c.items() if k.startswith("reason_")))
                    self.assertLessEqual(c["exact_allow"], c["prompt_grants"])
                    combined.update(c)
            self.assertEqual(dict(combined), receipt["totals"])
        self.assertEqual(len(inputs[0]), 4)
        self.assertEqual(inputs[0], inputs[1])
        self.assertEqual(inputs[0], inputs[2])
