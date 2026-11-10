"""Route verification via the Amazon Location Routes API.

Distances and ETAs reported to the agent must come from a real
``CalculateRoutes`` response. When the call fails this module returns ``None``
so callers surface an ``unverified`` gate instead of assuming a travel time.

The straight-line helper is used only to shortlist candidates before routing
and is always labelled as a straight-line figure, never as a routed distance.
"""

from __future__ import annotations

import functools
import math

import boto3

from .models import RouteLeg

REGION = "us-west-2"
EARTH_RADIUS_KM = 6371.0088


@functools.lru_cache(maxsize=1)
def _client():
    return boto3.client("geo-routes", region_name=REGION)


def straight_line_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km. Used for shortlisting only, never reported as a route."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    d_lat = p2 - p1
    d_lon = math.radians(lon2 - lon1)
    a = math.sin(d_lat / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(d_lon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(min(1.0, max(0.0, a))))


def verified_route(
    origin: tuple[float, float],
    destination: tuple[float, float],
    waypoints: list[tuple[float, float]] | None = None,
) -> RouteLeg | None:
    """Return a verified route, or None when the API call does not succeed.

    Coordinates are ``(latitude, longitude)``; the API expects
    ``[longitude, latitude]``.
    """
    request: dict = {
        "Origin": [origin[1], origin[0]],
        "Destination": [destination[1], destination[0]],
        "TravelMode": "Car",
    }
    if waypoints:
        request["Waypoints"] = [{"Position": [lon, lat]} for lat, lon in waypoints]

    try:
        response = _client().calculate_routes(**request)
    except Exception:
        # Never fabricate a distance or ETA; the caller reports "unverified".
        return None

    routes = response.get("Routes") or []
    if not routes:
        return None

    summary = routes[0].get("Summary") or {}
    if "Duration" not in summary or "Distance" not in summary:
        return None

    duration, distance = summary["Duration"], summary["Distance"]
    if not all(
        isinstance(value, (int, float)) and math.isfinite(value) and value >= 0 for value in (duration, distance)
    ):
        return None
    return RouteLeg(
        distance_km=round(distance / 1000.0, 2),
        eta_minutes=max(1, math.ceil(duration / 60.0)),
    )
