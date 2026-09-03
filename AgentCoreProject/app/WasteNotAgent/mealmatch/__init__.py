"""MealMatch: Rescue Circle extensions for the WasteNot starter.

Local Strands tools that reallocate cancelled surplus food to eligible rescue
recipients before expiry. Food safety, Halal, allergen, dietary, capacity, and
arrival-time rules are deterministic hard gates in ``gates.py``.
"""

from .tools import MEALMATCH_TOOLS

__all__ = ["MEALMATCH_TOOLS"]
