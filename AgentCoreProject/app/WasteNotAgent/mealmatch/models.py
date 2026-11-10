"""Typed data structures shared across the MealMatch tool layer."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

GateStatus = Literal["pass", "fail", "unverified"]


@dataclass(frozen=True)
class GateResult:
    """Outcome of a single deterministic hard gate."""

    gate: str
    status: GateStatus
    detail: str

    @property
    def blocking(self) -> bool:
        """True when this result must prevent an allocation."""
        return self.status != "pass"


@dataclass(frozen=True)
class Recipient:
    """A rescue recipient from the seeded recipients table.

    Contact details are deliberately not modelled so they cannot leak into
    tool output or logs.
    """

    recipient_id: str
    name: str
    capacity: int
    need: int
    latitude: float
    longitude: float
    dietary_needs: tuple[str, ...]
    allergens: tuple[str, ...] | None  # None means "not recorded in the table"
    receiving_from: datetime | None = None
    receiving_until: datetime | None = None


@dataclass(frozen=True)
class Donor:
    """A donor from the seeded donors table."""

    donor_id: str
    name: str
    donor_type: str
    latitude: float
    longitude: float


@dataclass(frozen=True)
class Driver:
    """A driver from the seeded drivers table (contact intentionally omitted)."""

    driver_id: str
    name: str
    vehicle: str
    available: bool


@dataclass(frozen=True)
class Surplus:
    """A registered surplus listing.

    ``holding_temp_c`` is the temperature the food has been held at since
    cooking, used to decide whether danger-zone time has accumulated.
    """

    listing_id: str
    donor_id: str
    food_type: str
    category: str
    portions: int
    dietary_tags: tuple[str, ...]
    allergens: tuple[str, ...]
    allergens_declared: bool
    cooked_minutes_ago: int
    holding_temp_c: float
    hours_remaining: float
    rescue_circle_opt_in: bool
    registered_at: datetime | None = None


@dataclass(frozen=True)
class RouteLeg:
    """A verified route returned by the Amazon Location Routes API."""

    distance_km: float
    eta_minutes: int
    source: str = "aws:geo-routes:CalculateRoutes"


@dataclass
class Allocation:
    """Portions assigned to one recipient (simulated demo state)."""

    recipient_id: str
    portions: int
    status: Literal["allocated", "cancelled", "delivered"] = "allocated"
    gates: list[GateResult] = field(default_factory=list)
    route: RouteLeg | None = None
