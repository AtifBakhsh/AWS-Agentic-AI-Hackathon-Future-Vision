"""Allocation planning: pure functions, no AWS calls, fully testable.

Ranking follows the KB "Matching rules":
  1. Reject any match violating a dietary need or allergy.
  2. Prefer recipients who can receive and serve before the safe window closes.
  3. Break ties by shortest travel distance, then by greatest recorded need.
"""

from __future__ import annotations

from dataclasses import dataclass

from .gates import evaluate_recipient, first_blocking
from .models import GateResult, Recipient, Surplus


@dataclass(frozen=True)
class Candidate:
    """A recipient evaluated against a surplus listing."""

    recipient: Recipient
    portions: int
    straight_line_km: float
    gates: list[GateResult]
    eligible: bool
    blocked_by: GateResult | None


@dataclass(frozen=True)
class PlannedAllocation:
    """One recipient's share of a listing."""

    recipient_id: str
    portions: int


def intended_portions(recipient: Recipient, remaining: int) -> int:
    """Portions to offer a recipient: their need, capped by capacity and stock."""
    return max(0, min(recipient.need, recipient.capacity, remaining))


def evaluate_candidates(
    surplus: Surplus,
    recipients: list[Recipient],
    distances: dict[str, float],
    etas: dict[str, int | None],
    remaining: int,
    exclude: frozenset[str] = frozenset(),
) -> list[Candidate]:
    """Evaluate every recipient and rank the eligible ones.

    ``distances`` holds straight-line km for shortlisting; ``etas`` holds
    verified ETAs (or None) keyed by recipient_id.
    """
    candidates: list[Candidate] = []
    for recipient in recipients:
        if recipient.recipient_id in exclude:
            continue
        portions = intended_portions(recipient, remaining)
        # Evaluate at least one portion so capacity/dietary reasons stay meaningful
        # when stock is already exhausted.
        gates = evaluate_recipient(
            surplus, recipient, portions or 1, etas.get(recipient.recipient_id)
        )
        blocking = first_blocking(gates)
        candidates.append(
            Candidate(
                recipient=recipient,
                portions=portions,
                straight_line_km=distances.get(recipient.recipient_id, float("inf")),
                gates=gates,
                eligible=blocking is None and portions > 0,
                blocked_by=blocking,
            )
        )

    candidates.sort(
        key=lambda c: (
            not c.eligible,          # eligible first
            c.straight_line_km,      # then nearest
            -c.recipient.need,       # then greatest need
            c.recipient.recipient_id,  # stable tiebreak
        )
    )
    return candidates


def plan_allocations(candidates: list[Candidate], available: int) -> list[PlannedAllocation]:
    """Fill available portions from eligible candidates in ranked order.

    Splits across multiple recipients when no single one can absorb the whole
    quantity, which is what Rescue Circle relies on after a cancellation.
    """
    plan: list[PlannedAllocation] = []
    remaining = available
    for candidate in candidates:
        if remaining <= 0:
            break
        if not candidate.eligible:
            continue
        share = min(
            remaining, candidate.recipient.need, candidate.recipient.capacity
        )
        if share <= 0:
            continue
        plan.append(PlannedAllocation(candidate.recipient.recipient_id, share))
        remaining -= share
    return plan
