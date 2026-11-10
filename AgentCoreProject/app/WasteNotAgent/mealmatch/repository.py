"""Read-only access to the pre-provisioned WasteNot tables.

Table names are always resolved from SSM under ``/app/workshop/wastenot`` so no
resource identifier is hardcoded and no new table is ever created. Contact
attributes present in the seeded rows are dropped at parse time so they cannot
reach tool output or logs.
"""

from __future__ import annotations

import functools
from datetime import datetime

import boto3

from .models import Donor, Driver, Recipient

REGION = "us-west-2"

SSM_DONORS = "/app/workshop/wastenot/donors-table"
SSM_RECIPIENTS = "/app/workshop/wastenot/recipients-table"
SSM_DRIVERS = "/app/workshop/wastenot/drivers-table"


@functools.lru_cache(maxsize=1)
def _ssm():
    return boto3.client("ssm", region_name=REGION)


@functools.lru_cache(maxsize=1)
def _ddb():
    return boto3.resource("dynamodb", region_name=REGION)


@functools.lru_cache(maxsize=8)
def _param(name: str) -> str:
    """Resolve one SSM parameter value, cached for the process lifetime."""
    return _ssm().get_parameter(Name=name)["Parameter"]["Value"]


def _scan(table_name: str) -> list[dict]:
    """Scan a table and return raw items."""
    table = _ddb().Table(table_name)
    response = table.scan()
    items = response.get("Items", [])
    while response.get("LastEvaluatedKey"):
        response = table.scan(ExclusiveStartKey=response["LastEvaluatedKey"])
        items.extend(response.get("Items", []))
    return items


def _tags(raw: object) -> tuple[str, ...]:
    """Split a comma or space separated attribute into normalised tokens."""
    if raw is None:
        return ()
    if isinstance(raw, (list, tuple, set)):
        return tuple(str(tag).strip().lower() for tag in raw if str(tag).strip())
    text = str(raw).strip().lower()
    if not text:
        return ()
    return tuple(part.strip() for part in text.replace(";", ",").replace(" ", ",").split(",") if part.strip())


def _timestamp(raw: object) -> datetime | None:
    """Missing or invalid receiving timestamps stay unverified at the gate."""
    if not isinstance(raw, str):
        return None
    try:
        value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo is not None else None


def load_donors() -> dict[str, Donor]:
    """Return seeded donors keyed by donor_id."""
    donors: dict[str, Donor] = {}
    for item in _scan(_param(SSM_DONORS)):
        donors[item["donor_id"]] = Donor(
            donor_id=item["donor_id"],
            name=item.get("name", ""),
            donor_type=item.get("type", ""),
            latitude=float(item["latitude"]),
            longitude=float(item["longitude"]),
        )
    return donors


def load_recipients() -> dict[str, Recipient]:
    """Return seeded recipients keyed by recipient_id.

    ``allergens`` is None when the attribute is absent from the row, which the
    allergen gate treats as "not recorded" rather than "no allergens".
    """
    recipients: dict[str, Recipient] = {}
    for item in _scan(_param(SSM_RECIPIENTS)):
        raw_allergens = item.get("allergens")
        recipients[item["recipient_id"]] = Recipient(
            recipient_id=item["recipient_id"],
            name=item.get("name", ""),
            capacity=int(item["capacity"]),
            need=int(item["need"]),
            latitude=float(item["latitude"]),
            longitude=float(item["longitude"]),
            dietary_needs=_tags(item.get("dietary_needs")),
            allergens=_tags(raw_allergens) if raw_allergens is not None else None,
            receiving_from=_timestamp(item.get("receiving_from")),
            receiving_until=_timestamp(item.get("receiving_until")),
        )
    return recipients


def load_drivers() -> dict[str, Driver]:
    """Return seeded drivers keyed by driver_id."""
    drivers: dict[str, Driver] = {}
    for item in _scan(_param(SSM_DRIVERS)):
        drivers[item["driver_id"]] = Driver(
            driver_id=item["driver_id"],
            name=item.get("name", ""),
            vehicle=item.get("vehicle", ""),
            available=str(item.get("available", "false")).strip().lower() == "true",
        )
    return drivers


def available_drivers() -> list[Driver]:
    """Drivers whose seeded ``available`` flag is true, sorted by id."""
    return sorted(
        (d for d in load_drivers().values() if d.available),
        key=lambda d: d.driver_id,
    )


def resolved_table_names() -> dict[str, str]:
    """The SSM-resolved table names, for inclusion in a Decision Receipt."""
    return {
        "donors": _param(SSM_DONORS),
        "recipients": _param(SSM_RECIPIENTS),
        "drivers": _param(SSM_DRIVERS),
    }
