"""Credential-free Rescue Circle example using MealMatch's real pure planner.

All people, routes, quantities and receiving windows are illustrative fixtures.
This script makes no AWS calls, sends no notifications, and records no delivery.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

APP_ROOT = Path(__file__).resolve().parents[1] / "AgentCoreProject/app/WasteNotAgent"
sys.path.insert(0, str(APP_ROOT))

from mealmatch.models import Recipient, Surplus  # noqa: E402
from mealmatch.planner import evaluate_candidates, plan_allocations  # noqa: E402


def sample_surplus(*, opt_in: bool = True, expired: bool = False) -> Surplus:
    """Return a clearly synthetic, fixed-clock listing for the worked example."""
    return Surplus(
        listing_id="DEMO-001",
        donor_id="DEMO-DONOR",
        food_type="vegetarian rice",
        category="cooked_rice_grain",
        portions=25,
        dietary_tags=("certified-halal", "vegetarian", "low-salt", "rice"),
        allergens=(),
        allergens_declared=True,
        cooked_minutes_ago=60,
        holding_temp_c=65.0,
        hours_remaining=0.0 if expired else 3.0,
        rescue_circle_opt_in=opt_in,
    )


def sample_recipients() -> list[Recipient]:
    """Build fictional recipient records with explicit receiving windows."""
    now = datetime.now(timezone.utc)
    window = {"receiving_from": now - timedelta(hours=1), "receiving_until": now + timedelta(hours=6)}
    return [
        Recipient("DEMO-A", "Shelter A", 40, 25, 24.72, 46.68, ("halal",), (), **window),
        Recipient("DEMO-B", "Community kitchen B", 20, 15, 24.71, 46.67, ("low-salt",), (), **window),
        Recipient("DEMO-C", "Community fridge C", 15, 10, 24.73, 46.69, ("vegetarian",), (), **window),
    ]


def run_scenario(
    *,
    opt_in: bool = True,
    donor_confirmed: bool = False,
    missing_route: bool = False,
    expired: bool = False,
) -> dict[str, Any]:
    """Plan an allocation, then replan after a simulated cancellation.

    The fixture ETAs exercise the real deterministic gates, but are never
    represented as Amazon Location results. This example has no live effects.
    """
    surplus = sample_surplus(opt_in=opt_in, expired=expired)
    recipients = sample_recipients()
    distances = {"DEMO-A": 0.02, "DEMO-B": 1.25, "DEMO-C": 1.27}
    etas = {"DEMO-A": 1, "DEMO-B": 6, "DEMO-C": 6}
    if missing_route:
        etas = dict.fromkeys(etas)

    def evaluate(available: int, exclude: frozenset[str] = frozenset()) -> tuple:
        candidates = evaluate_candidates(
            surplus,
            recipients,
            distances,
            etas,
            available,
            exclude=exclude,
        )
        return candidates, plan_allocations(candidates, available)

    def receipt(action: str, candidates: list, plan: list, next_action: str) -> dict:
        return {
            "action": action,
            "allocation": [asdict(entry) for entry in plan],
            "checks": [
                {
                    "recipient_id": candidate.recipient.recipient_id,
                    "eligible": candidate.eligible,
                    "gates": [
                        {
                            "gate": gate.gate,
                            "result": gate.status,
                            "detail": gate.detail.replace("verified ETA", "fixture ETA").replace(
                                "verified route", "fixture route"
                            ),
                        }
                        for gate in candidate.gates
                    ],
                }
                for candidate in candidates
            ],
            "route": {"verified": False, "source": "simulated-fixture", "eta_minutes_by_recipient": etas},
            "next_action": next_action,
        }

    candidates, initial = evaluate(surplus.portions)
    result: dict[str, Any] = {
        "data_source": "simulated-fixtures; real MealMatch gates and planner",
        "listing_id": surplus.listing_id,
        "external_side_effects": False,
        "delivered_meals": 0,
        "consent": {"rescue_circle_opt_in": opt_in, "donor_confirmed": donor_confirmed},
        "initial_plan": [asdict(entry) for entry in initial],
        "cancelled_recipient_id": None,
        "rescue_plan": [],
        "unallocated_portions": surplus.portions - sum(p.portions for p in initial),
        "receipts": [
            receipt(
                "propose_initial_allocation",
                candidates,
                initial,
                "simulate cancellation" if initial else "resolve blocking gates",
            )
        ],
    }
    if not initial:
        result["status"] = "blocked_by_safety_gates"
        return result

    cancelled = initial[0]
    result["cancelled_recipient_id"] = cancelled.recipient_id
    result["unallocated_portions"] += cancelled.portions
    if not opt_in and not donor_confirmed:
        result["status"] = "awaiting_donor_confirmation"
        result["receipts"].append(
            receipt(
                "rescue_circle_refused",
                [],
                [],
                "obtain explicit donor confirmation",
            )
        )
        return result

    candidates, rescued = evaluate(
        cancelled.portions,
        frozenset(
            [cancelled.recipient_id] + [p.recipient_id for p in initial[1:]],
        ),
    )
    result["rescue_plan"] = [asdict(entry) for entry in rescued]
    result["unallocated_portions"] -= sum(p.portions for p in rescued)
    result["status"] = "rescue_proposed" if rescued else "no_eligible_rescue_recipient"
    result["receipts"].append(
        receipt(
            "propose_rescue_allocation",
            candidates,
            rescued,
            "verify real routes and receiving hours before any live allocation; delivery is not recorded",
        )
    )
    return result


def main() -> int:
    """Print a compact worked example, or its complete JSON Decision Receipts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print complete structured receipts")
    parser.add_argument("--no-opt-in", action="store_true", help="demonstrate donor consent blocking")
    parser.add_argument("--confirm-rescue", action="store_true", help="simulate explicit donor consent")
    parser.add_argument("--missing-route", action="store_true", help="demonstrate fail-closed routing")
    parser.add_argument("--expired", action="store_true", help="demonstrate expiry rejection")
    args = parser.parse_args()
    result = run_scenario(
        opt_in=not args.no_opt_in,
        donor_confirmed=args.confirm_rescue,
        missing_route=args.missing_route,
        expired=args.expired,
    )
    if args.json:
        print(json.dumps(result, indent=2))
        return 0

    print("MEALMATCH / RESCUE CIRCLE")
    print("Simulated fixtures. Real gates and planner. No AWS calls or notifications.\n")
    print("Surplus      25 portions of vegetarian rice")
    initial = ", ".join(f"{p['recipient_id']} ({p['portions']})" for p in result["initial_plan"])
    print(f"Initial plan {initial or 'blocked by safety gates'}")
    print(f"Cancellation {result['cancelled_recipient_id'] or 'not applicable'}")
    rescue = ", ".join(f"{p['recipient_id']} ({p['portions']})" for p in result["rescue_plan"])
    print(f"Rescue plan  {rescue or result['status']}")
    print(f"Unallocated  {result['unallocated_portions']} portions")
    print("Delivered    0 meals (delivery has not been confirmed)")
    print("\nUse --json to inspect every gate and receipt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
