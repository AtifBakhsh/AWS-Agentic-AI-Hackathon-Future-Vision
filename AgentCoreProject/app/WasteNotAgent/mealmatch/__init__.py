"""MealMatch: Rescue Circle extensions for the WasteNot starter.

Local Strands tools that reallocate cancelled surplus food to eligible rescue
recipients before expiry. Food safety, Halal, allergen, dietary, capacity, and
arrival-time rules are deterministic hard gates in ``gates.py``.
"""


def __getattr__(name: str):
    if name == "MEALMATCH_TOOLS":
        from .tools import MEALMATCH_TOOLS

        return MEALMATCH_TOOLS
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = ["MEALMATCH_TOOLS"]
