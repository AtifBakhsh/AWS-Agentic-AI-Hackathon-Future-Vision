"""AWS adapters are exercised with explicit responses and no network calls."""

from types import SimpleNamespace

import pytest

from mealmatch import repository, routing


def test_scan_reads_all_dynamodb_pages(monkeypatch):
    calls = []

    def scan(**kwargs):
        calls.append(kwargs)
        if not kwargs:
            return {"Items": [{"recipient_id": "A"}], "LastEvaluatedKey": {"recipient_id": "A"}}
        return {"Items": [{"recipient_id": "B"}]}

    monkeypatch.setattr(repository, "_ddb", lambda: SimpleNamespace(Table=lambda name: SimpleNamespace(scan=scan)))
    assert repository._scan("seeded") == [{"recipient_id": "A"}, {"recipient_id": "B"}]
    assert calls == [{}, {"ExclusiveStartKey": {"recipient_id": "A"}}]


def test_receiving_timestamps_require_timezone():
    assert repository._timestamp("2026-11-10T12:00:00") is None
    assert repository._timestamp("2026-11-10T12:00:00Z").utcoffset().total_seconds() == 0
    assert repository._timestamp("invalid") is None


@pytest.mark.parametrize("duration,expected", [(60, 1), (61, 2), (119, 2), (120, 2)])
def test_route_rounds_eta_up_and_converts_coordinates(monkeypatch, duration, expected):
    calls = []

    def calculate_routes(**kwargs):
        calls.append(kwargs)
        return {"Routes": [{"Summary": {"Distance": 1250, "Duration": duration}}]}

    monkeypatch.setattr(routing, "_client", lambda: SimpleNamespace(calculate_routes=calculate_routes))
    route = routing.verified_route((24.7, 46.6), (24.8, 46.7), [(24.75, 46.65)])
    assert route.eta_minutes == expected
    assert route.distance_km == 1.25
    assert calls[0]["Origin"] == [46.6, 24.7]
    assert calls[0]["Waypoints"] == [{"Position": [46.65, 24.75]}]


@pytest.mark.parametrize("summary", [{}, {"Duration": -1, "Distance": 1}, {"Duration": float("nan"), "Distance": 1}])
def test_invalid_route_response_remains_unverified(monkeypatch, summary):
    monkeypatch.setattr(
        routing, "_client", lambda: SimpleNamespace(calculate_routes=lambda **kw: {"Routes": [{"Summary": summary}]})
    )
    assert routing.verified_route((24.7, 46.6), (24.8, 46.7)) is None


def test_legacy_lambda_reports_no_action_instead_of_fabricating_delivery():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[3] / "lambda_functions" / "wastenot" / "handler.py"
    spec = importlib.util.spec_from_file_location("legacy_wastenot", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result = module.handler({"recipient_id": "REC-01", "quantity": 25}, None)
    assert result["status"] == "unsupported"
    assert result["performed"] is False
    assert result["decision_receipt"]["allocation"] == []
