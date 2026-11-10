"""Deterministic hard gates for MealMatch allocations.

Every rule here is enforced in Python and returns a structured ``GateResult``.
Nothing in this module consults a model, and no gate can be waived by prompt
text. Deadline checks use the UTC clock; no function requires AWS access.

Gate order matters for the Decision Receipt but not for correctness: an
allocation is permitted only when every gate returns ``pass``.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta, timezone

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


def _contains_token(token: str, phrase: str) -> bool:
    """Match ingredient words without finding ham in shawarma or rum in crumbs."""
    return re.search(r"(?<![a-z])" + re.escape(phrase) + r"(?![a-z])", token) is not None


def _forbidden_hits(food_tokens: set[str], need: str) -> list[str]:
    # A positive label such as gluten-free must not match its own forbidden
    # ingredient; the same ingredient in a separate token still blocks it.
    satisfying = SATISFYING_TOKENS[need]
    return sorted(
        forbidden
        for forbidden in FORBIDDEN_TOKENS[need]
        if any(_contains_token(token, forbidden) for token in food_tokens if token not in satisfying)
    )


def check_holding_temperature(surplus: Surplus) -> GateResult:
    """Reject food held inside the 5-60 C danger zone beyond its safe window.

    Food held hot (>=60 C) or cold (<=5 C) does not accumulate danger-zone
    time. Food held at ambient temperature accumulates it from the moment it
    was cooked.
    """
    temp = surplus.holding_temp_c
    if not math.isfinite(temp) or surplus.cooked_minutes_ago < 0:
        return GateResult("holding_temperature", "fail", "invalid temperature or cooking age")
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
        (f"held at {temp:.0f}C in danger zone for {surplus.cooked_minutes_ago} min of a {window} min window"),
    )


def safe_minutes_remaining(surplus: Surplus) -> int:
    """Minutes of safe life left, bounded by both the KB window and the donor.

    Danger-zone time already elapsed is subtracted from the KB window. The
    donor's own stated remaining time is also respected, whichever is lower.
    """
    elapsed = 0.0
    if surplus.registered_at is not None:
        if surplus.registered_at.tzinfo is None:
            return 0
        elapsed = max(0.0, (datetime.now(timezone.utc) - surplus.registered_at).total_seconds() / 60)
    if not math.isfinite(surplus.hours_remaining) or not math.isfinite(surplus.holding_temp_c):
        return 0
    donor_minutes = max(0, surplus.hours_remaining * 60 - elapsed)
    window = ROOM_TEMP_WINDOW_MINUTES.get(surplus.category)
    if window is None:
        return max(0, math.floor(donor_minutes))

    in_danger_zone = DANGER_ZONE_MIN_C < surplus.holding_temp_c < DANGER_ZONE_MAX_C
    danger_elapsed = surplus.cooked_minutes_ago + elapsed if in_danger_zone else 0
    return max(0, math.floor(min(donor_minutes, window - danger_elapsed)))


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
            return GateResult("dietary", "fail", f"unknown dietary need '{need}'; failing closed")

        if any(re.search(r"\b(?:non[- ]?|not\s+)" + re.escape(need) + r"\b", token) for token in food_tokens):
            return GateResult("dietary", "fail", f"food explicitly negates '{need}'")
        hit = _forbidden_hits(food_tokens, need)
        if hit:
            return GateResult("dietary", "fail", f"food violates '{need}' (contains {', '.join(hit)})")

        assert satisfying is not None  # every forbidden key has a satisfying key
        if not any(t == token or _contains_token(token, t) for t in satisfying for token in food_tokens):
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
    if any(re.search(r"\b(?:non[- ]?|not\s+)halal\b", token) for token in food_tokens):
        return GateResult("halal", "fail", "food explicitly declared non-halal")
    hit = _forbidden_hits(food_tokens, "halal")
    if hit:
        return GateResult("halal", "fail", f"food contains non-halal items: {', '.join(hit)}")

    requires_halal = "halal" in _normalise(recipient.dietary_needs)
    satisfied = any(_contains_token(token, t) for t in SATISFYING_TOKENS["halal"] for token in food_tokens)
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
    if not surplus.allergens_declared:
        return GateResult("allergens", "fail", "food allergen information not declared; failing closed")
    aliases = {"peanut": "peanuts", "egg": "eggs", "nut": "nuts"}
    food_allergens = {aliases.get(a, a) for a in _normalise(surplus.allergens)}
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

    recipient_allergens = {aliases.get(a, a) for a in _normalise(recipient.allergens)}
    conflicts = sorted(food_allergens & recipient_allergens)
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
    return GateResult("capacity", "pass", f"{portions} portions within capacity {recipient.capacity}")


def check_arrival_before_expiry(surplus: Surplus, eta_minutes: int | None) -> GateResult:
    """Require a verified ETA that lands before the safe window closes.

    ``eta_minutes`` must come from the Amazon Location Routes API. ``None``
    means no verified route was obtained, which is reported as ``unverified``
    and blocks allocation rather than assuming a travel time.
    """
    if eta_minutes is not None and (not math.isfinite(eta_minutes) or eta_minutes < 0):
        return GateResult("arrival_before_expiry", "fail", "verified ETA must be finite and non-negative")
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


def check_receiving_window(recipient: Recipient, eta_minutes: int | None) -> GateResult:
    """Require an explicitly recorded, timezone-aware receiving window."""
    start, end = recipient.receiving_from, recipient.receiving_until
    if start is None or end is None or start.tzinfo is None or end.tzinfo is None:
        return GateResult("receiving_window", "unverified", "timezone-aware receiving hours not recorded")
    if eta_minutes is None:
        return GateResult("receiving_window", "unverified", "no verified ETA for receiving window")
    if not math.isfinite(eta_minutes) or eta_minutes < 0 or end <= start:
        return GateResult("receiving_window", "fail", "invalid ETA or receiving window")
    arrival = datetime.now(timezone.utc) + timedelta(minutes=eta_minutes)
    if not start <= arrival < end:
        return GateResult("receiving_window", "fail", "arrival falls outside the recorded receiving window")
    return GateResult("receiving_window", "pass", "arrival falls within the recorded receiving window")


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
        check_receiving_window(recipient, eta_minutes),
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
    parsed = tuple(part.strip() for part in text.replace(";", ",").split(",") if part.strip())
    return parsed, True


def known_allergen_tokens(allergens: tuple[str, ...]) -> tuple[str, ...]:
    """Subset of the given allergens that appear in the KB common-allergen list."""
    return tuple(a for a in allergens if a in COMMON_ALLERGENS)
