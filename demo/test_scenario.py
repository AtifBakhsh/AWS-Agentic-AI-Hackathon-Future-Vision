"""Offline acceptance checks for the documented Rescue Circle example."""

import unittest

from scenario import run_scenario


class RescueCircleExampleTests(unittest.TestCase):
    def test_cancelled_surplus_splits_without_inventing_portions(self) -> None:
        result = run_scenario()
        self.assertEqual(result["initial_plan"], [{"recipient_id": "DEMO-A", "portions": 25}])
        self.assertEqual(
            result["rescue_plan"],
            [
                {"recipient_id": "DEMO-B", "portions": 15},
                {"recipient_id": "DEMO-C", "portions": 10},
            ],
        )
        self.assertEqual(result["unallocated_portions"], 0)
        self.assertEqual(result["delivered_meals"], 0)
        self.assertFalse(result["external_side_effects"])
        self.assertTrue(all(not r["route"]["verified"] for r in result["receipts"]))

    def test_no_rescue_without_opt_in_or_explicit_confirmation(self) -> None:
        result = run_scenario(opt_in=False)
        self.assertEqual(result["status"], "awaiting_donor_confirmation")
        self.assertEqual(result["rescue_plan"], [])
        self.assertEqual(result["unallocated_portions"], 25)

    def test_explicit_confirmation_allows_a_proposal(self) -> None:
        result = run_scenario(opt_in=False, donor_confirmed=True)
        self.assertEqual(sum(p["portions"] for p in result["rescue_plan"]), 25)

    def test_no_plan_when_routes_are_missing(self) -> None:
        result = run_scenario(missing_route=True)
        self.assertEqual(result["status"], "blocked_by_safety_gates")
        self.assertEqual(result["initial_plan"], [])
        self.assertEqual(result["rescue_plan"], [])
        self.assertEqual(result["unallocated_portions"], 25)

    def test_expired_food_cannot_enter_a_plan(self) -> None:
        result = run_scenario(expired=True)
        self.assertEqual(result["initial_plan"], [])
        self.assertTrue(
            all(
                any(g["gate"] == "expiry" and g["result"] == "fail" for g in c["gates"])
                for c in result["receipts"][0]["checks"]
            )
        )


if __name__ == "__main__":
    unittest.main()
