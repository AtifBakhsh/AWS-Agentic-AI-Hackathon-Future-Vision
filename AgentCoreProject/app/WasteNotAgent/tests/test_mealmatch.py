"""Deterministic tests for the MealMatch safety gates and allocation planner.

No AWS calls: recipients, drivers, and ETAs are supplied as fixtures, so results
are identical on every run. Recipient fixtures mirror the seeded workshop rows
verified in us-west-2.
"""

from __future__ import annotations

import pytest

from mealmatch.gates import (
    check_allergens,
    check_arrival_before_expiry,
    check_capacity,
    check_dietary,
    check_halal,
    check_holding_temperature,
    declared_allergens,
    evaluate_recipient,
    first_blocking,
    safe_minutes_remaining,
)
from mealmatch.kb_rules import categorize_food
from mealmatch.models import Recipient, Surplus
from mealmatch.planner import evaluate_candidates, plan_allocations

# --- Fixtures mirroring the seeded tables ------------------------------------

REC_01 = Recipient("REC-01", "Cedar Avenue Shelter", 40, 25, 24.7205, 46.6815, ("halal",), None)
REC_02 = Recipient("REC-02", "Elderly Home", 20, 15, 24.7150, 46.6700, ("low-salt",), None)
REC_03 = Recipient("REC-03", "Community Fridge", 15, 10, 24.7300, 46.6900, ("vegetarian",), None)
ALL_RECIPIENTS = [REC_01, REC_02, REC_03]

# Straight-line km from DON-01 (24.7206, 46.6816); REC-01 is essentially adjacent.
DISTANCES = {"REC-01": 0.014, "REC-02": 1.253, "REC-03": 1.263}
# Verified ETAs stand in for CalculateRoutes responses.
ETAS: dict[str, int | None] = {"REC-01": 1, "REC-02": 6, "REC-03": 6}


def make_surplus(**overrides) -> Surplus:
    """Build the Rescue Circle scenario listing, with optional overrides.

    Scenario: DON-01 offers 25 portions of certified-halal, vegetarian,
    low-salt rice, no listed common allergens, cooked one hour ago and held
    above 60 C, with three hours remaining, donor opted into Rescue Circle.
    """
    allergens, declared = declared_allergens(overrides.pop("allergens", "none"))
    base = {
        "listing_id": "L-DON-01-001",
        "donor_id": "DON-01",
        "food_type": "vegetarian rice",
        "portions": 25,
        "dietary_tags": ("certified-halal", "halal", "vegetarian", "low-salt", "rice"),
        "allergens": allergens,
        "allergens_declared": declared,
        "cooked_minutes_ago": 60,
        "holding_temp_c": 65.0,
        "hours_remaining": 3.0,
        "rescue_circle_opt_in": True,
    }
    base["category"] = categorize_food(base["food_type"])
    base.update(overrides)
    return Surplus(**base)


# --- Food categorisation -----------------------------------------------------

def test_rice_categorised_as_grain_with_four_hour_window():
    assert categorize_food("vegetarian rice") == "cooked_rice_grain"


def test_chicken_biryani_uses_shorter_poultry_window():
    """Safety-first: a dish matching two categories takes the shorter window."""
    assert categorize_food("chicken biryani") == "cooked_meat_poultry"


# --- Safety rejection --------------------------------------------------------

def test_hot_holding_above_60c_passes():
    assert check_holding_temperature(make_surplus()).status == "pass"


def test_danger_zone_beyond_window_is_rejected():
    """Rice held at 25 C for 5 hours exceeds the KB 4-hour window."""
    surplus = make_surplus(holding_temp_c=25.0, cooked_minutes_ago=300)
    result = check_holding_temperature(surplus)
    assert result.status == "fail"
    assert "danger zone" in result.detail


def test_hot_holding_does_not_consume_the_window():
    """Held above 60 C, elapsed time is not charged against the window."""
    assert safe_minutes_remaining(make_surplus()) == 180  # donor-stated 3h is the binding limit


def test_danger_zone_time_reduces_remaining_life():
    surplus = make_surplus(holding_temp_c=25.0, cooked_minutes_ago=120)
    assert safe_minutes_remaining(surplus) == 120  # 240-minute window minus 120 elapsed


def test_expired_listing_is_rejected():
    surplus = make_surplus(hours_remaining=0.0)
    assert first_blocking(evaluate_recipient(surplus, REC_01, 25, 1)) is not None


# --- Dietary and Halal rejection --------------------------------------------

def test_all_three_seeded_recipients_pass_dietary_for_scenario_food():
    surplus = make_surplus()
    for recipient in ALL_RECIPIENTS:
        assert check_dietary(surplus, recipient).status == "pass", recipient.recipient_id


def test_pork_rejected_for_halal_recipient():
    surplus = make_surplus(food_type="pork sausage", dietary_tags=("pork",))
    assert check_halal(surplus, REC_01).status == "fail"


def test_meat_rejected_for_vegetarian_recipient():
    surplus = make_surplus(food_type="chicken biryani", dietary_tags=("halal", "chicken"))
    result = check_dietary(surplus, REC_03)
    assert result.status == "fail"
    assert "vegetarian" in result.detail


def test_salted_dish_rejected_for_low_salt_recipient():
    surplus = make_surplus(food_type="salted cured beef", dietary_tags=("halal", "salted"))
    assert check_dietary(surplus, REC_02).status == "fail"


def test_dietary_fails_closed_when_food_does_not_positively_satisfy():
    """Unlabelled food must not pass a halal requirement by omission."""
    surplus = make_surplus(food_type="mystery stew", dietary_tags=())
    assert check_dietary(surplus, REC_01).status == "fail"


def test_substring_bug_regression_non_halal_is_not_halal():
    """Guards the starter's `dietary_info not in dietary_needs` substring bug."""
    surplus = make_surplus(food_type="non-halal beef", dietary_tags=("non-halal",))
    assert check_halal(surplus, REC_01).status == "fail"


# --- Allergens ---------------------------------------------------------------

def test_declared_no_allergens_passes_when_recipient_allergens_unrecorded():
    assert check_allergens(make_surplus(), REC_01).status == "pass"


def test_undeclared_allergens_fails_closed():
    surplus = make_surplus()
    surplus = Surplus(**{**surplus.__dict__, "allergens": (), "allergens_declared": False})
    assert check_allergens(surplus, REC_01).status == "fail"


def test_declared_allergen_with_unrecorded_recipient_allergens_fails_closed():
    surplus = make_surplus(allergens="nuts")
    result = check_allergens(surplus, REC_01)
    assert result.status == "fail"
    assert "nuts" in result.detail


def test_recorded_allergen_conflict_is_rejected():
    recipient = Recipient("REC-99", "Test", 20, 10, 24.72, 46.68, ("halal",), ("nuts",))
    assert check_allergens(make_surplus(allergens="nuts"), recipient).status == "fail"


# --- Capacity ----------------------------------------------------------------

def test_capacity_rejects_oversized_allocation():
    result = check_capacity(REC_03, 25)  # capacity 15
    assert result.status == "fail"
    assert "exceeds capacity" in result.detail


def test_capacity_accepts_within_limit():
    assert check_capacity(REC_01, 25).status == "pass"  # capacity 40


def test_capacity_rejects_zero_portions():
    assert check_capacity(REC_01, 0).status == "fail"


# --- Arrival before expiry ---------------------------------------------------

def test_arrival_within_window_passes():
    assert check_arrival_before_expiry(make_surplus(), 6).status == "pass"


def test_arrival_after_window_is_rejected():
    surplus = make_surplus(hours_remaining=0.5)  # 30 minutes
    assert check_arrival_before_expiry(surplus, 45).status == "fail"


def test_missing_route_is_unverified_not_assumed():
    """No ETA must never be treated as a passing gate."""
    result = check_arrival_before_expiry(make_surplus(), None)
    assert result.status == "unverified"
    assert result.blocking is True


# --- Initial allocation ------------------------------------------------------

def test_initial_allocation_gives_all_25_to_rec_01():
    surplus = make_surplus()
    candidates = evaluate_candidates(surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25)
    plan = plan_allocations(candidates, 25)
    assert [(p.recipient_id, p.portions) for p in plan] == [("REC-01", 25)]


def test_nearest_eligible_recipient_ranks_first():
    surplus = make_surplus()
    candidates = evaluate_candidates(surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25)
    assert candidates[0].recipient.recipient_id == "REC-01"
    assert all(c.eligible for c in candidates)


def test_no_allocation_when_every_candidate_is_blocked():
    surplus = make_surplus(food_type="pork sausage", dietary_tags=("pork",))
    candidates = evaluate_candidates(surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25)
    assert plan_allocations(candidates, 25) == []


# --- Cancellation split (Rescue Circle) -------------------------------------

def test_cancellation_splits_15_and_10_across_rec_02_and_rec_03():
    """REC-01 cancels 25 portions; no single recipient can absorb them."""
    surplus = make_surplus()
    candidates = evaluate_candidates(
        surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25, exclude=frozenset({"REC-01"})
    )
    plan = plan_allocations(candidates, 25)
    assert [(p.recipient_id, p.portions) for p in plan] == [("REC-02", 15), ("REC-03", 10)]
    assert sum(p.portions for p in plan) == 25


def test_cancelled_recipient_is_excluded_from_reallocation():
    surplus = make_surplus()
    candidates = evaluate_candidates(
        surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25, exclude=frozenset({"REC-01"})
    )
    assert "REC-01" not in {c.recipient.recipient_id for c in candidates}


def test_split_never_exceeds_individual_capacity():
    surplus = make_surplus()
    candidates = evaluate_candidates(
        surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 25, exclude=frozenset({"REC-01"})
    )
    by_id = {r.recipient_id: r for r in ALL_RECIPIENTS}
    for entry in plan_allocations(candidates, 25):
        assert entry.portions <= by_id[entry.recipient_id].capacity


def test_forty_portions_fill_two_recipients_by_rank():
    """Total seeded need is 50, so 40 portions are fully placeable."""
    surplus = make_surplus(portions=40)
    candidates = evaluate_candidates(surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 40)
    plan = plan_allocations(candidates, 40)
    assert [(p.recipient_id, p.portions) for p in plan] == [("REC-01", 25), ("REC-02", 15)]


def test_surplus_beyond_total_need_is_left_unallocated():
    """Offering 60 must not invent capacity: total recorded need is 50."""
    surplus = make_surplus(portions=60)
    candidates = evaluate_candidates(surplus, ALL_RECIPIENTS, DISTANCES, ETAS, 60)
    plan = plan_allocations(candidates, 60)
    assert sum(p.portions for p in plan) == 50  # 25 + 15 + 10
    assert 60 - sum(p.portions for p in plan) == 10  # honestly unplaced


# --- Confirmation requirements ----------------------------------------------

@pytest.fixture(autouse=True)
def _clean_state():
    """Reset in-memory demo state around each test that touches it."""
    from mealmatch import state

    state.reset()
    yield
    state.reset()


def test_confirm_delivery_refuses_without_exact_confirmation():
    from mealmatch import state
    from mealmatch.tools import confirm_delivery
    from mealmatch.state import Listing

    state.put(Listing(surplus=make_surplus()))
    for bad in ("", "yes", "confirm", "CONFIRMED", "ok"):
        out = confirm_delivery(confirmation=bad, listing_id="L-DON-01-001")
        notes = out["decision_receipt"]["notes"]
        assert any("refused" in n for n in notes), bad
        assert state.get("L-DON-01-001").delivered is False


def test_confirm_delivery_refuses_when_not_dispatched():
    from mealmatch import state
    from mealmatch.tools import confirm_delivery
    from mealmatch.state import Listing

    state.put(Listing(surplus=make_surplus()))
    out = confirm_delivery(confirmation="CONFIRM", listing_id="L-DON-01-001")
    assert any("no dispatched driver" in n for n in out["decision_receipt"]["notes"])
    assert state.get("L-DON-01-001").delivered is False


def test_rescue_circle_refuses_without_opt_in_or_confirmation():
    from mealmatch import state
    from mealmatch.tools import run_rescue_circle
    from mealmatch.state import Listing

    state.put(Listing(surplus=make_surplus(rescue_circle_opt_in=False)))
    out = run_rescue_circle("L-DON-01-001", donor_confirmed=False)
    assert any("did not opt into" in n for n in out["decision_receipt"]["notes"])


def test_impact_is_zero_until_delivery_is_confirmed():
    from mealmatch import state
    from mealmatch.tools import get_impact
    from mealmatch.models import Allocation
    from mealmatch.state import Listing

    listing = Listing(surplus=make_surplus())
    listing.allocations.append(Allocation("REC-01", 25))  # allocated, not delivered
    state.put(listing)
    impact = get_impact("L-DON-01-001")["decision_receipt"]["impact"]
    assert impact["meals_rescued"] == 0
    assert impact["cost_avoided"] == 0


def test_current_listing_resolves_without_explicit_id():
    """Conversational fallback: flow tools use the last registered listing."""
    from mealmatch import state
    from mealmatch.tools import record_cancellation, register_surplus

    state.reset()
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
    lid = reg["decision_receipt"]["listing_id"]
    assert state.current_id() == lid

    # No listing_id passed: the tool must resolve the current listing.
    out = record_cancellation(recipient_id="REC-99")
    assert out["decision_receipt"]["listing_id"] == lid


def test_flow_tool_without_listing_and_no_registration_is_handled():
    """With nothing registered, a flow tool refuses cleanly, not with a crash."""
    from mealmatch import state
    from mealmatch.tools import find_matches

    state.reset()
    out = find_matches()
    assert "register" in out["decision_receipt"]["next_action"].lower()


def test_reset_demo_clears_state():
    from mealmatch import state
    from mealmatch.tools import reset_demo
    from mealmatch.state import Listing

    state.put(Listing(surplus=make_surplus()))
    assert len(state.all_listings()) == 1
    reset_demo()
    assert state.all_listings() == []
