import copy
import json
import unittest
from pathlib import Path

from toneproof.calibration import read_plan
from toneproof.measurement import Invalid, read_session


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def fixture(name):
    return json.loads((EXAMPLES / f"{name}.json").read_text(encoding="utf-8"))


class DelayBudgetTest(unittest.TestCase):
    def setUp(self):
        self.session = read_session(fixture("session"))
        self.outputs = self.session["outputs"]
        self.rate = self.session["rate"]
        self.budgets = self.session["delay_budget"]

    def test_session_keeps_one_budget_per_output(self):
        self.assertEqual([row["output"] for row in self.budgets], self.outputs)
        left = self.budgets[0]
        self.assertEqual((left["existing"], left["total_limit"], left["in_measurement"]), (6, 10, True))
        self.assertFalse(self.budgets[1]["in_measurement"])

    def test_budget_requires_the_exact_contract(self):
        raw = copy.deepcopy(fixture("session"))
        del raw["delay_budget"]
        with self.assertRaises(Invalid):
            read_session(raw)
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"][0]["unexpected"] = 1
        with self.assertRaises(Invalid):
            read_session(raw)

    def test_budget_rejects_unknown_duplicate_and_inverted_rows(self):
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"][0]["output"] = "ghost"
        with self.assertRaises(Invalid):
            read_session(raw)
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"][1] = dict(raw["delay_budget"][0])
        with self.assertRaises(Invalid):
            read_session(raw)
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"][0]["existing"] = raw["delay_budget"][0]["total_limit"] + 1
        with self.assertRaises(Invalid):
            read_session(raw)
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"][0]["in_measurement"] = "true"
        with self.assertRaises(Invalid):
            read_session(raw)

    def test_plan_without_budgets_keeps_the_legacy_contract(self):
        plan = read_plan(fixture("corrected"), self.outputs, self.rate)
        self.assertEqual([row["delay"] for row in plan["channels"]], [4, 8, 0])

    def test_added_plus_existing_may_reach_but_not_cross_the_limit(self):
        plan = fixture("corrected")
        plan["channels"][0]["delay"] = 4  # 4 added + 6 existing == 10
        read_plan(plan, self.outputs, self.rate, self.budgets)
        plan["channels"][0]["delay"] = 5  # totals 11
        with self.assertRaises(Invalid) as blocked:
            read_plan(plan, self.outputs, self.rate, self.budgets)
        self.assertIn("total limit 10", str(blocked.exception))

    def test_empty_budget_list_disables_the_ceiling(self):
        raw = copy.deepcopy(fixture("session"))
        raw["delay_budget"] = []
        session = read_session(raw)
        plan = fixture("corrected")
        plan["channels"][0]["delay"] = self.rate // 4
        read_plan(plan, session["outputs"], self.rate, session["delay_budget"])


if __name__ == "__main__":
    unittest.main()
