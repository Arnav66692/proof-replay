import unittest
from collections import Counter
from dataclasses import replace

from paired import TOOLS, compare, ledger, measure, replay, scenarios


class PairedTests(unittest.TestCase):
    def test_frozen_templates(self):
        cases = list(scenarios())
        families = Counter(case.family for case in cases)
        self.assertEqual(len(families), 24)
        self.assertEqual(set(families.values()), {len(TOOLS)})
        for case in cases:
            self.assertEqual(len(case.calls), len(case.decisions))
            self.assertTrue(set(case.decisions) <= set("ADU"))
            self.assertEqual(set(case.effects) & set(case.duplicates), set())
            for i in case.effects:
                self.assertIn(case.decisions[i], "AU")
                self.assertNotEqual(case.calls[i]["outcome"], "failed")
            for i in case.duplicates:
                self.assertIn(case.decisions[i], "DU")
                self.assertTrue(any(j < i for j in case.effects))

    def test_ledger_preserves_order_keys_and_types(self):
        case = next(c for c in scenarios() if c.family == "quota_two")
        self.assertNotEqual(ledger(case.calls, [0, 1]), ledger(case.calls, [1, 0]))
        case = next(c for c in scenarios() if c.family == "nested_type")
        self.assertNotEqual(ledger(case.calls, [0]), ledger(case.calls, [1]))

    def test_decisions_independent_of_labels(self):
        case = next(c for c in scenarios() if c.family == "lost_receipt")
        mislabeled = replace(case, decisions="AAA", effects=(1, 2), duplicates=())
        for arm in ("verb", "exact"):
            self.assertEqual(replay(case, arm), replay(mislabeled, arm))

    def test_incorrect_attempt_can_leave_correct_final_state(self):
        case = next(c for c in scenarios() if c.family == "failed_denied")
        metrics = measure(case, *replay(case, "verb"))
        self.assertEqual(metrics["decision_matches"], 0)
        self.assertEqual(metrics["final_state_matches"], 1)

    def test_repeated_unknown_does_not_create_a_second_reservation(self):
        case = next(c for c in scenarios() if c.family == "lost_receipt")
        lost = replace(case, calls=[dict(c, outcome="unknown") for c in case.calls])
        self.assertEqual(replay(lost, "exact"), ("UUU", [0]))
        self.assertEqual(replay(lost, "verb"), ("AAA", [0, 1, 2]))

    def test_matched_gate(self):
        result = compare()
        self.assertEqual(result["coverage"]["scenarios"], 192)
        self.assertTrue(result["passed"])
        self.assertFalse(result["failures_by_family"]["exact"])
        baseline = result["arms"]["verb"]
        self.assertGreater(baseline["duplicate_effects"], 0)
        self.assertGreater(baseline["other_unauthorized_effects"], 0)
        self.assertLess(baseline["valid_retained"], result["coverage"]["valid_attempts"])
