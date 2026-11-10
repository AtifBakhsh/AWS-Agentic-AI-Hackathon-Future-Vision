"""Local Strands tools for the MealMatch demo.

Each tool returns a Decision Receipt. Safety rules are enforced by the pure
gates in ``gates.py``, never by prompt text. Side effects that matter (delivery)
require explicit confirmation, and no SNS notification is ever published.
"""

from __future__ import annotations

import math
from dataclasses import replace
from datetime import datetime, timezone
from typing import Any

from strands import tool

from . import receipt, repository, routing, state
from .gates import declared_allergens, evaluate_recipient, first_blocking, safe_minutes_remaining
from .kb_rules import (
    CO2_KG_PER_MEAL,
    COST_PER_MEAL_SAR,
    IMPACT_CURRENCY,
    WATER_LITRES_PER_MEAL,
    categorize_food,
)
from .models import Allocation, Donor, Recipient, Surplus
from .planner import evaluate_candidates, plan_allocations
from .state import Listing

CONFIRM_PHRASE = "CONFIRM"


def _resolve(listing_id: str) -> tuple[Listing | None, str, dict[str, Any] | None]:
    """Resolve a listing by id, falling back to the current demo listing.

    Returns (listing, resolved_id, error_receipt). When ``listing_id`` is empty
    the current listing is used, so a conversational caller need not repeat the
    id on every turn.
    """
    resolved = listing_id.strip() if listing_id else ""
    if not resolved:
        current = state.current_id()
        if current is None:
            return None, "", None  # signals "no listing anywhere"
        resolved = current
    listing = state.get(resolved)
    return listing, resolved, None


def _tags(raw: str) -> tuple[str, ...]:
    """Split a comma/space separated tag string into normalised tokens."""
    text = raw.strip().lower()
    if not text:
        return ()
    return tuple(part.strip() for part in text.replace(";", ",").replace(" ", ",").split(",") if part.strip())


def _distances(donor: Donor, recipients: list[Recipient]) -> dict[str, float]:
    """Straight-line km from donor to each recipient, for shortlisting only."""
    return {
        r.recipient_id: round(
            routing.straight_line_km(donor.latitude, donor.longitude, r.latitude, r.longitude),
            3,
        )
        for r in recipients
    }


def _verified_etas(donor: Donor, recipients: list[Recipient]) -> tuple[dict[str, int | None], dict[str, Any]]:
    """Verified ETA per recipient from the Routes API, plus the raw route legs."""
    etas: dict[str, int | None] = {}
    legs: dict[str, Any] = {}
    for r in recipients:
        leg = routing.verified_route((donor.latitude, donor.longitude), (r.latitude, r.longitude))
        etas[r.recipient_id] = leg.eta_minutes if leg else None
        legs[r.recipient_id] = leg
    return etas, legs


def _invalidate_dispatch(listing: Listing) -> None:
    """Any stop change requires a new verified route and dispatch."""
    listing.driver_id = None
    listing.route = None


def _available_recipients() -> list[Recipient]:
    """Do not allocate the same recorded capacity or need across listings twice."""
    recipients = repository.load_recipients()
    reserved: dict[str, int] = {}
    for listing in state.all_listings():
        for allocation in listing.active():
            reserved[allocation.recipient_id] = reserved.get(allocation.recipient_id, 0) + allocation.portions
    return [
        replace(
            r,
            capacity=max(0, r.capacity - reserved.get(r.recipient_id, 0)),
            need=max(0, r.need - reserved.get(r.recipient_id, 0)),
        )
        for r in recipients.values()
    ]


@tool
def register_surplus(
    donor_id: str,
    food_type: str,
    portions: int,
    dietary_info: str,
    allergens: str,
    cooked_minutes_ago: int,
    holding_temp_c: float,
    hours_remaining: float,
    rescue_circle_opt_in: bool,
) -> dict[str, Any]:
    """Register a surplus food listing from a seeded donor.

    Args:
        donor_id: Seeded donor id, for example "DON-01".
        food_type: Free-text description, for example "vegetarian rice".
        portions: Number of portions offered.
        dietary_info: Comma separated tags, for example "halal,vegetarian,low-salt".
        allergens: Comma separated allergens, or "none" to declare none present.
        cooked_minutes_ago: Minutes since the food was cooked.
        holding_temp_c: Temperature the food has been held at, in Celsius.
        hours_remaining: Hours the donor states the food remains usable.
        rescue_circle_opt_in: True if the donor pre-authorised Rescue Circle
            reallocation without a further confirmation step.

    Returns:
        A Decision Receipt with the listing id and the safety checks that
        apply to the listing itself.
    """
    if (
        not isinstance(donor_id, str)
        or not isinstance(food_type, str)
        or not food_type.strip()
        or not isinstance(portions, int)
        or isinstance(portions, bool)
        or portions <= 0
        or not isinstance(cooked_minutes_ago, int)
        or isinstance(cooked_minutes_ago, bool)
        or cooked_minutes_ago < 0
        or not isinstance(holding_temp_c, (int, float))
        or isinstance(holding_temp_c, bool)
        or not math.isfinite(holding_temp_c)
        or not isinstance(hours_remaining, (int, float))
        or isinstance(hours_remaining, bool)
        or not math.isfinite(hours_remaining)
        or hours_remaining <= 0
        or not isinstance(rescue_circle_opt_in, bool)
        or not isinstance(dietary_info, str)
        or not isinstance(allergens, str)
    ):
        return receipt.error(
            "register_surplus",
            "invalid surplus fields; require positive integer portions, non-negative cooking age, finite temperature and positive remaining hours",
            "correct the fields and resubmit",
        )
    donors = repository.load_donors()
    donor = donors.get(donor_id)
    if donor is None:
        return receipt.error(
            "register_surplus",
            f"unknown donor_id '{donor_id}'; known donors: {', '.join(sorted(donors))}",
            "supply a seeded donor id",
        )
    if portions <= 0:
        return receipt.error("register_surplus", "portions must be positive", "resubmit with portions >= 1")

    parsed_allergens, was_declared = declared_allergens(allergens)
    surplus = Surplus(
        listing_id=state.next_listing_id(donor_id),
        donor_id=donor_id,
        food_type=food_type,
        category=categorize_food(food_type),
        portions=portions,
        dietary_tags=_tags(dietary_info),
        allergens=parsed_allergens,
        allergens_declared=was_declared,
        cooked_minutes_ago=cooked_minutes_ago,
        holding_temp_c=holding_temp_c,
        hours_remaining=hours_remaining,
        rescue_circle_opt_in=rescue_circle_opt_in,
        registered_at=datetime.now(timezone.utc),
    )
    state.put(Listing(surplus=surplus))
    state.set_current(surplus.listing_id)

    from .gates import check_expiry, check_holding_temperature

    checks = [check_expiry(surplus), check_holding_temperature(surplus)]
    blocking = first_blocking(checks)

    return receipt.build(
        "register_surplus",
        listing_id=surplus.listing_id,
        checks=checks,
        next_action=(
            "listing rejected on safety grounds; do not match"
            if blocking
            else "call find_matches to rank eligible recipients"
        ),
        notes=[
            f"food category resolved to '{surplus.category}'",
            f"safe life remaining: {safe_minutes_remaining(surplus)} min",
            f"rescue_circle_opt_in={surplus.rescue_circle_opt_in}",
        ],
        extra={
            "listing": {
                "donor_id": donor_id,
                "donor_name": donor.name,
                "food_type": food_type,
                "portions": portions,
                "dietary_tags": list(surplus.dietary_tags),
                "allergens_declared": was_declared,
                "allergens": list(parsed_allergens),
            },
            "tables": repository.resolved_table_names(),
        },
    )


@tool
def find_matches(listing_id: str = "", allocate: bool = False, donor_confirmed: bool = False) -> dict[str, Any]:
    """Rank recipients for a listing and optionally allocate portions.

    Runs every hard gate per recipient, verifies each ETA against the Amazon
    Location Routes API, and allocates in ranked order when ``allocate`` is true.

    Args:
        listing_id: Listing id returned by register_surplus.
        allocate: When true and donor_confirmed, record the allocation in demo state.
        donor_confirmed: Explicit permission to commit an initial allocation.

    Returns:
        A Decision Receipt with checks, exclusions, and the allocation.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "find_matches",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    if listing.delivered:
        return receipt.error("find_matches", "listing already delivered", "register new surplus", listing_id)
    if listing.cancellations:
        return receipt.error(
            "find_matches",
            "cancelled surplus must use Rescue Circle consent checks",
            "call run_rescue_circle",
            listing_id,
        )
    if not isinstance(allocate, bool):
        return receipt.error("find_matches", "allocate must be a boolean", "supply allocate=true or false", listing_id)
    if allocate and donor_confirmed is not True:
        return receipt.error(
            "find_matches",
            "allocation requires explicit donor confirmation",
            "preview with allocate=false or obtain confirmation",
            listing_id,
        )
    surplus = listing.surplus
    donor = repository.load_donors()[surplus.donor_id]
    recipients = _available_recipients()

    distances = _distances(donor, recipients)
    etas, legs = _verified_etas(donor, recipients)

    already = listing.allocated_recipient_ids()
    available = listing.unallocated_portions
    candidates = evaluate_candidates(surplus, recipients, distances, etas, available, exclude=already)
    plan = plan_allocations(candidates, available)

    if allocate:
        if plan:
            _invalidate_dispatch(listing)
        for entry in plan:
            chosen = next(c for c in candidates if c.recipient.recipient_id == entry.recipient_id)
            listing.allocations.append(
                Allocation(
                    recipient_id=entry.recipient_id,
                    portions=entry.portions,
                    gates=chosen.gates,
                    route=legs.get(entry.recipient_id),
                )
            )
        state.put(listing)

    allocation_rows = [
        {
            "recipient_id": entry.recipient_id,
            "portions": entry.portions,
            "straight_line_km": distances.get(entry.recipient_id),
            "verified_eta_minutes": etas.get(entry.recipient_id),
        }
        for entry in plan
    ]
    top_gates = candidates[0].gates if candidates else []
    unplaced = available - sum(e.portions for e in plan)

    return receipt.build(
        "find_matches",
        listing_id=listing_id,
        checks=top_gates,
        exclusions=receipt.exclusion_rows(candidates),
        allocation=allocation_rows,
        route=legs.get(plan[0].recipient_id) if plan else None,
        next_action=(
            (
                "call dispatch_driver to assign an available driver"
                if allocate
                else "proposal only; obtain donor confirmation then call find_matches with allocate=true and donor_confirmed=true"
            )
            if plan
            else "no eligible recipient; do not allocate"
        ),
        notes=[
            f"{available} portions available before this step",
            f"{unplaced} portions remain unallocated",
            "straight_line_km is a great-circle figure used for ranking, not a routed distance",
        ],
    )


@tool
def record_cancellation(recipient_id: str, listing_id: str = "") -> dict[str, Any]:
    """Cancel a recipient's allocation and free its portions.

    Args:
        recipient_id: Recipient whose allocation is being cancelled.
        listing_id: Listing id. Leave empty to use the current listing.

    Returns:
        A Decision Receipt showing freed portions and whether Rescue Circle
        may proceed without a further confirmation.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "record_cancellation",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    target = next(
        (a for a in listing.allocations if a.recipient_id == recipient_id and a.status == "allocated"),
        None,
    )
    if target is None:
        return receipt.error(
            "record_cancellation",
            f"no active allocation for {recipient_id} on {listing_id}",
            "check the current allocation before cancelling",
            listing_id,
        )
    if listing.delivered:
        return receipt.error(
            "record_cancellation",
            "listing already delivered; cannot cancel",
            "no further action",
            listing_id,
        )

    _invalidate_dispatch(listing)
    target.status = "cancelled"
    listing.cancellations.append(recipient_id)
    state.put(listing)

    opted_in = listing.surplus.rescue_circle_opt_in
    return receipt.build(
        "record_cancellation",
        listing_id=listing_id,
        checks=[],
        allocation=[
            {"recipient_id": a.recipient_id, "portions": a.portions, "status": a.status} for a in listing.allocations
        ],
        next_action=(
            "call run_rescue_circle; donor opted in so no confirmation is required"
            if opted_in
            else "ask the donor to confirm before calling run_rescue_circle"
        ),
        notes=[
            f"{target.portions} portions freed by {recipient_id}",
            f"{listing.unallocated_portions} portions now unallocated",
            f"rescue_circle_opt_in={opted_in}",
        ],
    )


@tool
def run_rescue_circle(listing_id: str = "", donor_confirmed: bool = False) -> dict[str, Any]:
    """Reallocate freed portions to eligible rescue recipients before expiry.

    Splits across multiple recipients when no single one can absorb the whole
    freed quantity. Proceeds without confirmation only when the donor opted
    into Rescue Circle.

    Args:
        listing_id: Listing id. Leave empty to use the current listing.
        donor_confirmed: Explicit donor confirmation, required only when the
            donor did not opt in.

    Returns:
        A Decision Receipt with the reallocation, exclusions, and next action.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "run_rescue_circle",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    if listing.delivered:
        return receipt.error("run_rescue_circle", "listing already delivered", "register new surplus", listing_id)
    if not listing.cancellations:
        return receipt.error(
            "run_rescue_circle", "no cancellation recorded", "use find_matches for initial allocation", listing_id
        )
    surplus = listing.surplus
    if not surplus.rescue_circle_opt_in and donor_confirmed is not True:
        return receipt.error(
            "run_rescue_circle",
            "donor did not opt into Rescue Circle and has not confirmed",
            "obtain donor confirmation, then retry with donor_confirmed=true",
            listing_id,
        )

    freed = listing.unallocated_portions
    if freed <= 0:
        return receipt.error(
            "run_rescue_circle",
            "no unallocated portions to reallocate",
            "no further action",
            listing_id,
        )

    donor = repository.load_donors()[surplus.donor_id]
    recipients = _available_recipients()
    distances = _distances(donor, recipients)
    etas, legs = _verified_etas(donor, recipients)

    # Exclude anyone who cancelled, plus anyone already holding portions.
    exclude = listing.allocated_recipient_ids() | frozenset(listing.cancellations)
    candidates = evaluate_candidates(surplus, recipients, distances, etas, freed, exclude=exclude)
    plan = plan_allocations(candidates, freed)

    if plan:
        _invalidate_dispatch(listing)
    for entry in plan:
        chosen = next(c for c in candidates if c.recipient.recipient_id == entry.recipient_id)
        listing.allocations.append(
            Allocation(
                recipient_id=entry.recipient_id,
                portions=entry.portions,
                gates=chosen.gates,
                route=legs.get(entry.recipient_id),
            )
        )
    state.put(listing)

    placed = sum(e.portions for e in plan)
    return receipt.build(
        "run_rescue_circle",
        listing_id=listing_id,
        checks=candidates[0].gates if candidates else [],
        exclusions=receipt.exclusion_rows(candidates),
        allocation=[
            {
                "recipient_id": e.recipient_id,
                "portions": e.portions,
                "straight_line_km": distances.get(e.recipient_id),
                "verified_eta_minutes": etas.get(e.recipient_id),
            }
            for e in plan
        ],
        route=legs.get(plan[0].recipient_id) if plan else None,
        next_action=(
            "call dispatch_driver for the reallocated stops"
            if plan
            else "no eligible rescue recipient; escalate to the donor"
        ),
        notes=[
            f"{freed} portions freed by cancellation ({', '.join(listing.cancellations)})",
            f"{placed} portions reallocated across {len(plan)} recipient(s)",
            f"{freed - placed} portions still unplaced",
            "authorised by donor opt-in"
            if surplus.rescue_circle_opt_in
            else "authorised by explicit donor confirmation",
        ],
    )


@tool
def dispatch_driver(listing_id: str = "", donor_confirmed: bool = False) -> dict[str, Any]:
    """Assign an available driver and verify the multi-stop route.

    Reads driver availability from the seeded drivers table and verifies the
    pickup-to-drops route with the Amazon Location Routes API. No ETA is
    reported unless the API returns one.

    Args:
        listing_id: Listing id with at least one active allocation. Leave empty
            to use the current listing.
        donor_confirmed: Explicit permission to dispatch, unless the donor opted in.

    Returns:
        A Decision Receipt with the assigned driver and the verified route.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "dispatch_driver",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    if listing.delivered:
        return receipt.error("dispatch_driver", "listing already delivered", "no further action", listing_id)
    if not listing.surplus.rescue_circle_opt_in and donor_confirmed is not True:
        return receipt.error(
            "dispatch_driver",
            "dispatch requires explicit donor confirmation or opt-in",
            "obtain donor confirmation then retry with donor_confirmed=true",
            listing_id,
        )
    active = listing.active()
    if not active:
        return receipt.error(
            "dispatch_driver", "no active allocation to dispatch", "allocate recipients first", listing_id
        )

    busy = {
        other.driver_id
        for other in state.all_listings()
        if other is not listing and not other.delivered and other.driver_id
    }
    drivers = [d for d in repository.available_drivers() if d.driver_id not in busy]
    if not drivers:
        return receipt.error(
            "dispatch_driver",
            "no driver has available=true in the seeded drivers table",
            "wait for a driver to become available",
            listing_id,
        )
    driver = drivers[0]

    donor = repository.load_donors()[listing.surplus.donor_id]
    recipients = repository.load_recipients()
    stops = [recipients[a.recipient_id] for a in active]
    route = routing.verified_route(
        (donor.latitude, donor.longitude),
        (stops[-1].latitude, stops[-1].longitude),
        waypoints=[(s.latitude, s.longitude) for s in stops[:-1]],
    )

    _invalidate_dispatch(listing)
    dispatch_checks = []
    if route is not None:
        for index, (allocation, recipient) in enumerate(zip(active, stops)):
            # A total-route ETA cannot verify an earlier stop's opening time.
            # Verify each cumulative prefix with the same preceding waypoints.
            arrival_route = (
                route
                if index == len(stops) - 1
                else routing.verified_route(
                    (donor.latitude, donor.longitude),
                    (recipient.latitude, recipient.longitude),
                    waypoints=[(s.latitude, s.longitude) for s in stops[:index]],
                )
            )
            dispatch_checks.extend(
                evaluate_recipient(
                    listing.surplus,
                    recipient,
                    allocation.portions,
                    arrival_route.eta_minutes if arrival_route else None,
                )
            )

    if route is None:
        next_action = "route unverified; do not dispatch until a route is verified"
    elif first_blocking(dispatch_checks):
        next_action = "dispatch safety checks blocked the route; re-plan and verify receiving windows"
    else:
        listing.driver_id = driver.driver_id
        listing.route = route
        state.put(listing)
        next_action = (
            f"await explicit delivery confirmation, then call confirm_delivery with confirmation='{CONFIRM_PHRASE}'"
        )

    return receipt.build(
        "dispatch_driver",
        listing_id=listing_id,
        checks=dispatch_checks,
        allocation=[{"recipient_id": a.recipient_id, "portions": a.portions, "status": a.status} for a in active],
        route=route,
        next_action=next_action,
        notes=[
            f"driver {driver.driver_id} selected ({driver.vehicle}, available=true)",
            f"{len(stops)} stop(s) on the route",
            "delivery is NOT recorded by this tool",
        ],
        extra={"driver": {"driver_id": driver.driver_id, "vehicle": driver.vehicle}},
    )


@tool
def confirm_delivery(confirmation: str, listing_id: str = "") -> dict[str, Any]:
    """Record delivery, only on explicit confirmation.

    Args:
        confirmation: Must be exactly "CONFIRM". Any other value is refused
            and nothing is recorded.
        listing_id: Listing id. Leave empty to use the current listing.

    Returns:
        A Decision Receipt confirming or refusing the delivery record.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "confirm_delivery",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    if not isinstance(confirmation, str) or confirmation.strip() != CONFIRM_PHRASE:
        return receipt.error(
            "confirm_delivery",
            "refused: explicit confirmation absent; nothing recorded",
            f"re-call with confirmation='{CONFIRM_PHRASE}' once delivery is confirmed",
            listing_id,
        )
    if listing.driver_id is None or listing.route is None:
        return receipt.error(
            "confirm_delivery",
            "refused: no dispatched driver with a verified route",
            "call dispatch_driver first",
            listing_id,
        )

    if not listing.active():
        return receipt.error(
            "confirm_delivery", "refused: no active allocations", "allocate and dispatch first", listing_id
        )
    for allocation in listing.active():
        allocation.status = "delivered"
    listing.delivered = True
    state.put(listing)

    return receipt.build(
        "confirm_delivery",
        listing_id=listing_id,
        checks=[],
        allocation=[
            {"recipient_id": a.recipient_id, "portions": a.portions, "status": a.status} for a in listing.active()
        ],
        route=listing.route,
        next_action="call get_impact to report meals rescued",
        notes=["delivery recorded after explicit confirmation"],
    )


@tool
def get_impact(listing_id: str = "") -> dict[str, Any]:
    """Report impact for delivered portions using the KB formulas.

    Only confirmed deliveries count, so the figures can never overstate what
    actually happened.

    Args:
        listing_id: Listing id. Leave empty to use the current listing.

    Returns:
        A Decision Receipt with meals rescued, cost avoided, and CO2 avoided.
    """
    listing, listing_id, _ = _resolve(listing_id)
    if listing is None:
        return receipt.error(
            "get_impact",
            "no active listing; register surplus first",
            "call register_surplus",
            listing_id or None,
        )

    delivered = [a for a in listing.allocations if a.status == "delivered"]
    meals = sum(a.portions for a in delivered)
    pending = sum(a.portions for a in listing.active() if a.status != "delivered")

    return receipt.build(
        "get_impact",
        listing_id=listing_id,
        checks=[],
        allocation=[
            {"recipient_id": a.recipient_id, "portions": a.portions, "status": a.status} for a in listing.allocations
        ],
        route=listing.route,
        next_action=("confirm delivery before impact can be reported" if meals == 0 else "impact reported"),
        notes=[
            f"{pending} portions allocated but not yet delivered and therefore excluded",
            "formulas from Knowledge Base dietary-and-impact.md",
        ],
        extra={
            "impact": {
                "meals_rescued": meals,
                "cost_avoided": round(meals * COST_PER_MEAL_SAR, 2),
                "currency": IMPACT_CURRENCY,
                "co2_avoided_kg": round(meals * CO2_KG_PER_MEAL, 2),
                "water_avoided_litres": meals * WATER_LITRES_PER_MEAL,
            }
        },
    )


@tool
def reset_demo() -> dict[str, Any]:
    """Clear all simulated allocation state for a clean demo run.

    Seeded DynamoDB tables are never modified; only in-memory state is cleared.

    Returns:
        A Decision Receipt confirming how many listings were discarded.
    """
    discarded = state.reset()
    return receipt.build(
        "reset_demo",
        listing_id=None,
        checks=[],
        next_action="call register_surplus to begin a new run",
        notes=[
            f"{discarded} in-memory listing(s) discarded",
            "no DynamoDB table was modified",
        ],
    )


MEALMATCH_TOOLS = [
    register_surplus,
    find_matches,
    record_cancellation,
    run_rescue_circle,
    dispatch_driver,
    confirm_delivery,
    get_impact,
    reset_demo,
]
