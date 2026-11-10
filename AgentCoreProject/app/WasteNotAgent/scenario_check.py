"""End-to-end Rescue Circle scenario check against live AWS reads.

Exercises the tool sequence directly (no model in the loop), displaying real
Decision Receipts. Missing recipient windows or unavailable routing remain blocked;
this script does not manufacture data to force a successful rescue.

Read-only against DynamoDB/SSM; the only outbound calls are table scans and
Amazon Location CalculateRoutes.
"""

from __future__ import annotations

import argparse
import json

from mealmatch.tools import (
    confirm_delivery,
    dispatch_driver,
    find_matches,
    get_impact,
    record_cancellation,
    register_surplus,
    reset_demo,
    run_rescue_circle,
)

SEP = "=" * 72


def show(title: str, payload: dict) -> None:
    """Print a receipt section compactly."""
    r = payload["decision_receipt"]
    print(f"\n{SEP}\n{title}\n{SEP}")
    print(f"action      : {r['action']}")
    print(f"listing_id  : {r['listing_id']}")
    if r["checks"]:
        print("checks      :")
        for c in r["checks"]:
            print(f"  [{c['result']:>10}] {c['gate']}: {c['detail']}")
    if r["exclusions"]:
        print("exclusions  :")
        for e in r["exclusions"]:
            print(f"  {e['recipient_id']} blocked by {e['gate']} ({e['result']}): {e['reason']}")
    if r["allocation"]:
        print("allocation  :")
        for a in r["allocation"]:
            extra = ""
            if a.get("verified_eta_minutes") is not None:
                extra = f"  verified_eta={a['verified_eta_minutes']}min"
            if a.get("status"):
                extra += f"  status={a['status']}"
            print(f"  {a['recipient_id']}: {a['portions']} portions{extra}")
    print(f"route       : {json.dumps(r['route'])}")
    if "driver" in r:
        print(f"driver      : {json.dumps(r['driver'])}")
    if "impact" in r:
        print(f"impact      : {json.dumps(r['impact'])}")
    print(f"next_action : {r['next_action']}")
    for n in r["notes"]:
        print(f"note        : {n}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Read workshop AWS tables and call Amazon Location")
    args = parser.parse_args()
    if not args.live:
        parser.error(
            "AWS calls require --live. For the offline scenario run python3 demo/scenario.py from the repository root."
        )
    reset_demo()

    reg = register_surplus(
        donor_id="DON-01",
        food_type="vegetarian rice",
        portions=25,
        dietary_info="certified-halal,halal,vegetarian,low-salt,rice",
        allergens="none",
        cooked_minutes_ago=60,
        holding_temp_c=65.0,
        hours_remaining=3.0,
        rescue_circle_opt_in=True,
    )
    show("1. register_surplus - DON-01, 25 portions, held hot at 65C", reg)
    listing_id = reg["decision_receipt"]["listing_id"]

    show(
        "2. find_matches - initial allocation with explicit scenario consent",
        find_matches(listing_id, allocate=True, donor_confirmed=True),
    )
    show("3. record_cancellation - REC-01 cancels", record_cancellation(recipient_id="REC-01", listing_id=listing_id))
    show("4. run_rescue_circle - reallocate freed portions", run_rescue_circle(listing_id))
    show(
        "5. dispatch_driver - available driver + verified route with scenario consent",
        dispatch_driver(listing_id, donor_confirmed=True),
    )
    show(
        "6. confirm_delivery - WITHOUT confirmation (must refuse)",
        confirm_delivery(confirmation="", listing_id=listing_id),
    )
    show("7. get_impact - nothing delivered, must report zero", get_impact(listing_id))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
