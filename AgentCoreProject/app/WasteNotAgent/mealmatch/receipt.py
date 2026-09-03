"""Decision Receipt construction.

A receipt reports what was checked, what was excluded and why, what was
allocated, which route was verified, and what happens next. It deliberately
contains no reasoning narrative, no contact details, and no credentials.
"""

from __future__ import annotations

from typing import Any

from .models import GateResult, RouteLeg
from .planner import Candidate
from .state import STATE_LABEL


def gate_rows(gates: list[GateResult]) -> list[dict[str, str]]:
    """Render gate results for a receipt."""
    return [{"gate": g.gate, "result": g.status, "detail": g.detail} for g in gates]


def exclusion_rows(candidates: list[Candidate]) -> list[dict[str, str]]:
    """Render every rejected candidate with the specific gate that blocked it."""
    rows: list[dict[str, str]] = []
    for candidate in candidates:
        if candidate.eligible or candidate.blocked_by is None:
            continue
        rows.append(
            {
                "recipient_id": candidate.recipient.recipient_id,
                "gate": candidate.blocked_by.gate,
                "result": candidate.blocked_by.status,
                "reason": candidate.blocked_by.detail,
            }
        )
    return rows


def route_row(route: RouteLeg | None) -> dict[str, Any]:
    """Render a route, making the unverified case explicit."""
    if route is None:
        return {
            "verified": False,
            "note": "no verified route; ETA and distance not assumed",
        }
    return {
        "verified": True,
        "distance_km": route.distance_km,
        "eta_minutes": route.eta_minutes,
        "source": route.source,
    }


def build(
    action: str,
    *,
    listing_id: str | None = None,
    checks: list[GateResult] | None = None,
    exclusions: list[dict[str, str]] | None = None,
    allocation: list[dict[str, Any]] | None = None,
    route: RouteLeg | None = None,
    next_action: str,
    notes: list[str] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Assemble a Decision Receipt."""
    receipt: dict[str, Any] = {
        "decision_receipt": {
            "action": action,
            "listing_id": listing_id,
            "checks": gate_rows(checks or []),
            "exclusions": exclusions or [],
            "allocation": allocation or [],
            "route": route_row(route),
            "next_action": next_action,
            "data_source": STATE_LABEL,
            "notes": notes or [],
        }
    }
    if extra:
        receipt["decision_receipt"].update(extra)
    return receipt


def error(
    action: str,
    message: str,
    next_action: str,
    listing_id: str | None = None,
) -> dict[str, Any]:
    """A receipt describing a refusal or precondition failure."""
    return build(
        action,
        listing_id=listing_id,
        checks=[],
        next_action=next_action,
        notes=[message],
    )
