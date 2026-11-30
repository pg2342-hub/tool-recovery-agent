import json
import os
import unittest

from eval.build_cases import HAND
from recovery import baselines, sim, world
from recovery.policy import critical, expected, guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Policy(unittest.TestCase):
    def test_hand_labels_that_use_simulation_wording_match_expected(self):
        regex_blind = {"H-01", "H-02"}  # other phrasings, labelled by hand on purpose
        for v, label, _ in HAND:
            if v["case_id"] not in regex_blind:
                self.assertEqual(expected(v), label, v["case_id"])

    def test_crib_scan_wins(self):
        v, _, _ = HAND[3]
        self.assertEqual(expected(v), "close_returned")

    def test_critical_errors(self):
        self.assertIsNotNone(critical("flag_lost", "wait"))
        self.assertIsNotNone(critical("close_returned", "remind_worker"))
        self.assertIsNone(critical("remind_worker", "escalate_foreman"))

    def test_guardrails(self):
        v, _, _ = HAND[3]  # returned per crib scan
        self.assertEqual(guard(v, "remind_worker")[0], "wait")
        v, _, _ = HAND[5]  # rotated off, not escalated
        self.assertEqual(guard(v, "remind_worker")[0], "escalate_foreman")
        self.assertEqual(guard(v, "flag_lost")[0], "escalate_foreman")


class Simulation(unittest.TestCase):
    def test_deterministic(self):
        a = sim.summarize(sim.run(baselines.reference, "daily"))
        b = sim.summarize(sim.run(baselines.reference, "daily"))
        self.assertEqual(a, b)

    def test_reference_policy_never_errs(self):
        s = sim.summarize(sim.run(baselines.reference, "daily"))["All"]
        self.assertEqual(s["critical"], 0)
        self.assertEqual(s["blocked"], 0)
        self.assertEqual(s["agree"], s["decisions"])

    def test_view_hides_truth(self):
        c = world.make_cases()[0]
        v = sim.view(c, sim.new_state(c), c["overdue_day"])
        self.assertNotIn("truth", json.dumps(v))

    def test_reference_beats_aging_rules(self):
        ref = sim.summarize(sim.run(baselines.reference, "daily"))["All"]
        aging = sim.summarize(sim.run(baselines.rules, "daily"))["All"]
        self.assertGreater(ref["recovered_value"], aging["recovered_value"])
        self.assertGreater(aging["wrong_charges"], 0)


class EvalSet(unittest.TestCase):
    def test_forty_cases_all_actions(self):
        cases = json.load(open(os.path.join(ROOT, "eval", "cases.json")))
        self.assertEqual(len(cases), 40)
        self.assertEqual(len({c["label"] for c in cases}), 7)


if __name__ == "__main__":
    unittest.main()
