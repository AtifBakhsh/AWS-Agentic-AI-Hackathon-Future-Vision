"""Deterministic hard gates for MealMatch allocations.

Every rule here is enforced in Python and returns a structured ``GateResult``.
Nothing in this module consults a model, and no gate can be waived by prompt
text. All functions are pure so they can be tested without AWS access.

Gate order matters for the Decision Receipt but not for correctness: an
allocation is permitted only when every gate returns ``pass``.
"""

from __future__ import annotations

from .kb_rules import (
    COMMON_ALLERGENS,
    DANGER_ZONE_MAX_C,
    DANGER_ZONE_MIN_C,
    FORBIDDEN_TOKENS,
    ROOM_TEMP_WINDOW_MINUTES,
    SATISFYING_TOKENS,
)
from .models import GateResult, Recipient, Surplus


def _normalise(tokens: tuple[str, ...]) -> set[str]:
    """Lowercase and strip a token tuple for comparison."""
    return {t.strip().lower() for t in tokens if t and t.strip()}


def check_holding_temperature(surplus: Surplus) -> GateResult:
    """Reject food held inside the 5-60 C danger zone beyond its safe window.

    Food held hot (>=60 C) or cold (<=5 C) does not accumulate danger-zone
    time. Food held at ambient temperature accumulates it from the moment it
    was cooked.
    """
    temp = surplus.holding_temp_c
    if temp >= DANGER_ZONE_MAX_C:
        return GateResult(
            "holding_temperature",
            "pass",
            f"held hot at {temp:.0f}C (>= {DANGER_ZONE_MAX_C:.0f}C), outside danger zone",
        )
    if temp <= DANGER_ZONE_MIN_C:
        return GateResult(
            "holding_temperature",
            "pass",
            f"held cold at {temp:.0f}C (<= {DANGER_ZONE_MIN_C:.0f}C), outside danger zone",
        )

    window = ROOM_TEMP_WINDOW_MINUTES.get(surplus.category)
    if window is None:
        return GateResult(
            "holding_temperature",
            "fail",
            f"{surplus.category} has no safe room-temperature window; held at {temp:.0f}C",
        )
    if surplus.cooked_minutes_ago >= window:
        return GateResult(
            "holding_temperature",
            "fail",
            (
                f"held at {temp:.0f}C in danger zone for {surplus.cooked_minutes_ago} min; "
                f"{surplus.category} window is {window} min"
            ),
        )
    return GateResult(
        "holding_temperature",
        "pass",
        (
            f"held at {temp:.0f}C in danger zone for {surplus.cooked_minutes_ago} min "
            f"of a {window} min window"
        ),
    )


def safe_minutes_remaining(surplus: Surplus) -> int:
    """Minutes of safe life left, bounded by both the KB window and the donor.

    Danger-zone time already elapsed is subtracted from the KB window. The
    donor's own stated remaining time is also respected, whichever is lower.
    """
    donor_minutes = int(surplus.hours_remaining * 60)
    window = ROOM_TEMP_WINDOW_MINUTES.get(surplus.category)
    if window is None:
        return max(0, donor_minutes)

    in_danger_zone = DANGER_ZONE_MIN_C < surplus.holding_temp_c < DANGER_ZONE_MAX_C
    elapsed = surplus.cooked_minutes_ago if in_danger_zone else 0
    return max(0, min(donor_minutes, window - elapsed))


def check_expiry(surplus: Surplus) -> GateResult:
    """Reject listings with no safe life left."""
    remaining = safe_minutes_remaining(surplus)
    if remaining <= 0:
        return GateResult("expiry", "fail", "no safe holding time remains")
    return GateResult("expiry", "pass", f"{remaining} min of safe holding time remains")


def check_dietary(surplus: Surplus, recipient: Recipient) -> GateResult:
    """Enforce the KB dietary matrix as a hard rule.

    A need is satisfied only when the food carries a positively satisfying tag
    and carries none of the forbidden tokens. Unknown combinations fail closed.
    """
    food_tokens = _normalise(surplus.dietary_tags) | {surplus.food_type.strip().lower()}
    needs = _normalise(recipient.dietary_needs)
    if not needs:
        return GateResult("dietary", "pass", "recipient records no dietary needs")

    for need in sorted(needs):
        forbidden = FORBIDDEN_TOKENS.get(need)
        satisfying = SATISFYING_TOKENS.get(need)
        if forbidden is None:
            return GateResult(
                "dietary", "fail", f"unknown dietary need '{need}'; failing closed"
            )

        hit = sorted(t for t in forbidden if any(t in token for token in food_tokens))
        if hit:
            return GateResult(
                "dietary", "fail", f"food violates '{need}' (contains {', '.join(hit)})"
            )

        assert satisfying is not None  # every forbidden key has a satisfying key
        if not any(t in token for t in satisfying for token in food_tokens):
            return GateResult(
                "dietary",
                "fail",
                f"food does not positively satisfy '{need}'; failing closed",
            )

    return GateResult("dietary", "pass", f"satisfies {', '.join(sorted(needs))}")


def check_halal(surplus: Surplus, recipient: Recipient) -> GateResult:
    """Explicit Halal gate, reported separately from other dietary needs.

    Halal is surfaced on its own because it is a stated regional requirement,
    even when the recipient does not record it as a dietary need.
    """
    food_tokens = _normalise(surplus.dietary_tags) | {surplus.food_type.strip().lower()}
    forbidden = FORBIDDEN_TOKENS["halal"]
    hit = sorted(t for t in forbidden if any(t in token for token in food_tokens))
    if hit:
        return GateResult("halal", "fail", f"food contains non-halal items: {', '.join(hit)}")

    requires_halal = "halal" in _normalise(recipient.dietary_needs)
    satisfied = any(
        t in token for t in SATISFYING_TOKENS["halal"] for token in food_tokens
    )
    if requires_halal and not satisfied:
        return GateResult("halal", "fail", "recipient requires halal; food is not certified")
    if satisfied:
        return GateResult("halal", "pass", "food carries a halal-satisfying tag")
    return GateResult("halal", "pass", "no non-halal items present; recipient does not require halal")


def check_allergens(surplus: Surplus, recipient: Recipient) -> GateResult:
    """Block allergen conflicts, failing closed when information is missing.

    KB rule: "When allergen information is missing, do not assume it is safe."
    The seeded recipients table has no allergens attribute, so a recipient with
    unrecorded allergens combined with a food that declares allergens is
    treated as a conflict.
    """
    food_allergens = _normalise(surplus.allergens)
    if recipient.allergens is None:
        if food_allergens:
            return GateResult(
                "allergens",
                "fail",
                (
                    f"food declares {', '.join(sorted(food_allergens))} but recipient "
                    "allergens are not recorded; failing closed"
                ),
            )
        if not surplus.allergens_declared:
            return GateResult(
                "allergens",
                "fail",
                "food allergen information not declared and recipient allergens not recorded",
            )
        return GateResult(
            "allergens",
            "pass",
            "food declares no common allergens; recipient allergens not recorded",
        )

    conflicts = sorted(food_allergens & _normalise(recipient.allergens))
    if conflicts:
        return GateResult("allergens", "fail", f"allergen conflict: {', '.join(conflicts)}")
    return GateResult("allergens", "pass", "no recorded allergen conflict")


def check_capacity(recipient: Recipient, portions: int) -> GateResult:
    """Reject allocations larger than the recipient can accept."""
    if portions <= 0:
        return GateResult("capacity", "fail", "portion count must be positive")
    if portions > recipient.capacity:
        return GateResult(
            "capacity",
            "fail",
            f"{portions} portions exceeds capacity {recipient.capacity}",
        )
    return GateResult(
        "capacity", "pass", f"{portions} portions within capacity {recipient.capacity}"
    )


def check_arrival_before_expiry(surplus: Surplus, eta_minutes: int | None) -> GateResult:
    """Require a verified ETA that lands before the safe window closes.

    ``eta_minutes`` must come from the Amazon Location Routes API. ``None``
    means no verified route was obtained, which is reported as ``unverified``
    and blocks allocation rather than assuming a travel time.
    """
    if eta_minutes is None:
        return GateResult(
            "arrival_before_expiry",
            "unverified",
            "no verified route available; ETA not assumed",
        )
    remaining = safe_minutes_remaining(surplus)
    if eta_minutes >= remaining:
        return GateResult(
            "arrival_before_expiry",
            "fail",
            f"verified ETA {eta_minutes} min exceeds {remaining} min of safe life",
        )
    return GateResult(
        "arrival_before_expiry",
        "pass",
        f"verified ETA {eta_minutes} min inside {remaining} min of safe life",
    )


def evaluate_recipient(
    surplus: Surplus,
    recipient: Recipient,
    portions: int,
    eta_minutes: int | None,
) -> list[GateResult]:
    """Run every per-recipient gate and return results in receipt order."""
    return [
        check_expiry(surplus),
        check_holding_temperature(surplus),
        check_halal(surplus, recipient),
        check_dietary(surplus, recipient),
        check_allergens(surplus, recipient),
        check_capacity(recipient, portions),
        check_arrival_before_expiry(surplus, eta_minutes),
    ]


def first_blocking(gates: list[GateResult]) -> GateResult | None:
    """Return the first non-passing gate, or None when all pass."""
    return next((g for g in gates if g.blocking), None)


def declared_allergens(raw: str) -> tuple[tuple[str, ...], bool]:
    """Parse an allergen string into (allergens, was_declared).

    Accepts "none"/"no"/"nil" as an explicit declaration of no allergens, which
    is different from an empty string meaning "not declared".
    """
    text = raw.strip().lower()
    if not text:
        return (), False
    if text in {"none", "no", "nil", "no allergens", "none declared"}:
        return (), True
    parsed = tuple(
        part.strip() for part in text.replace(";", ",").split(",") if part.strip()
    )
    return parsed, True


def known_allergen_tokens(allergens: tuple[str, ...]) -> tuple[str, ...]:
    """Subset of the given allergens that appear in the KB common-allergen list."""
    return tuple(a for a in allergens if a in COMMON_ALLERGENS)
