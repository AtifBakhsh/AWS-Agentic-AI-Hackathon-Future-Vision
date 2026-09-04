"""In-memory allocation state for the MealMatch demo.

SIMULATED DEMO STATE. Nothing here is persisted. No DynamoDB table is created
or written: the seeded donor, recipient, and driver tables are read-only inputs.
State lives for the lifetime of the process and is cleared by ``reset()``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .models import Allocation, RouteLeg, Surplus

STATE_LABEL = "simulated-demo-state (in-memory, not persisted)"


@dataclass
class Listing:
    """A surplus listing plus its allocation history."""

    surplus: Surplus
    allocations: list[Allocation] = field(default_factory=list)
    cancellations: list[str] = field(default_factory=list)
    driver_id: str | None = None
    route: RouteLeg | None = None
    delivered: bool = False

    @property
    def active_portions(self) -> int:
        """Portions currently held by non-cancelled allocations."""
        return sum(a.portions for a in self.allocations if a.status != "cancelled")

    @property
    def unallocated_portions(self) -> int:
        """Portions not currently assigned to any active allocation."""
        return max(0, self.surplus.portions - self.active_portions)

    def active(self) -> list[Allocation]:
        """Allocations that have not been cancelled."""
        return [a for a in self.allocations if a.status != "cancelled"]

    def allocated_recipient_ids(self) -> frozenset[str]:
        """Recipients holding an active allocation."""
        return frozenset(a.recipient_id for a in self.active())


_LISTINGS: dict[str, Listing] = {}
_COUNTER = {"n": 0}
# The most recently registered listing. Lets conversational tools resolve
# "that listing" without the model having to remember the id across turns.
_CURRENT: dict[str, str | None] = {"id": None}


def reset() -> int:
    """Clear all simulated state. Returns the number of listings discarded."""
    count = len(_LISTINGS)
    _LISTINGS.clear()
    _COUNTER["n"] = 0
    _CURRENT["id"] = None
    return count


def set_current(listing_id: str) -> None:
    """Mark a listing as the current one for this demo run."""
    _CURRENT["id"] = listing_id


def current_id() -> str | None:
    """Id of the current listing, or None when nothing is registered."""
    return _CURRENT["id"]


def next_listing_id(donor_id: str) -> str:
    """Deterministic listing id, stable within a process run."""
    _COUNTER["n"] += 1
    return f"L-{donor_id}-{_COUNTER['n']:03d}"


def put(listing: Listing) -> None:
    """Store or replace a listing."""
    _LISTINGS[listing.surplus.listing_id] = listing


def get(listing_id: str) -> Listing | None:
    """Fetch a listing by id."""
    return _LISTINGS.get(listing_id)


def all_listings() -> list[Listing]:
    """All listings in insertion order."""
    return list(_LISTINGS.values())
