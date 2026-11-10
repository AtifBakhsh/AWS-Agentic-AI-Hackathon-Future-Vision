"""Retired starter tools: refuse operations unsupported by the safe runtime.

MealMatch tools execute inside AgentCore via mealmatch.tools. This historical
Lambda package must never report matches, dispatch, or delivery as completed.
It deliberately creates no AWS clients and performs no side effects.
"""

from __future__ import annotations

from typing import Any


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Explain the migration instead of executing unsafe starter placeholders."""
    return {
        "status": "unsupported",
        "performed": False,
        "decision_receipt": {
            "action": "legacy_gateway_tool",
            "checks": [],
            "allocation": [],
            "route": {"verified": False},
            "notes": ["Legacy starter tools are disabled; no action was performed."],
            "next_action": "Use the MealMatch AgentCore runtime with deterministic safety gates and explicit consent.",
        },
    }
