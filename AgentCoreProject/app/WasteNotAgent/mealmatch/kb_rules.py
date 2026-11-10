"""Food-safety and dietary constants derived from the WasteNot Knowledge Base.

Source documents (Knowledge Base DNFYCE7M1Q, data source XTWQOJS8RE, us-west-2):
  - s3://workshop-wastenot-kb-840641587978-us-west-2/food-safety-guidelines.md
  - s3://workshop-wastenot-kb-840641587978-us-west-2/dietary-and-impact.md

These values are transcribed from those documents, not invented. They back the
deterministic hard gates in ``gates.py``; the agent prompt cannot override them.
"""

from __future__ import annotations

from typing import Final

# --- Temperature danger zone -------------------------------------------------
# KB: "Bacteria grow fastest between about 5 C and 60 C." Cold food must be held
# at or below 5 C, hot food at or above 60 C, until handover.
DANGER_ZONE_MIN_C: Final[float] = 5.0
DANGER_ZONE_MAX_C: Final[float] = 60.0

# --- Safe holding windows ----------------------------------------------------
# KB "Safe holding time by type" table. Minutes out of refrigeration
# (cumulative, not a fresh clock at pickup). ``None`` means the KB lists no
# room-temperature window for that category.
ROOM_TEMP_WINDOW_MINUTES: Final[dict[str, int | None]] = {
    "cooked_rice_grain": 4 * 60,
    "cooked_meat_poultry": 2 * 60,
    "cooked_seafood": 2 * 60,
    "prepared_vegetarian": 4 * 60,
    "dairy_dessert": 2 * 60,
    "bread_baked": 24 * 60,  # KB: "1 to 2 days" - lower bound, safety-first
    "fresh_produce": None,  # KB lists "n/a"
}

# Keyword -> category. Ordered longest-first at match time so "chicken biryani"
# resolves to the poultry category, whose window is shorter than rice.
FOOD_CATEGORY_KEYWORDS: Final[dict[str, tuple[str, ...]]] = {
    "cooked_meat_poultry": (
        "chicken",
        "poultry",
        "beef",
        "lamb",
        "mutton",
        "meat",
        "kabsa",
        "shawarma",
        "kofta",
    ),
    "cooked_seafood": ("fish", "seafood", "shrimp", "prawn"),
    "dairy_dessert": ("dessert", "custard", "pudding", "ice cream", "cheesecake", "dairy"),
    "cooked_rice_grain": ("rice", "biryani", "grain", "pasta", "couscous", "bulgur"),
    "prepared_vegetarian": ("vegetarian", "vegan", "salad", "vegetable", "lentil", "beans"),
    "bread_baked": ("bread", "pastry", "cake", "bun", "croissant", "baked"),
    "fresh_produce": ("produce", "fruit", "raw vegetable"),
}

# --- Dietary constraint matrix ----------------------------------------------
# KB "Dietary constraints" table. For each recipient need: tokens that make the
# food ineligible, plus tokens that positively satisfy the need.
FORBIDDEN_TOKENS: Final[dict[str, tuple[str, ...]]] = {
    "halal": ("pork", "bacon", "ham", "lard", "non-halal", "alcohol", "wine", "beer", "rum"),
    "vegetarian": ("meat", "chicken", "poultry", "beef", "lamb", "mutton", "fish", "seafood", "shrimp", "gelatin"),
    "vegan": (
        "meat",
        "chicken",
        "poultry",
        "beef",
        "lamb",
        "fish",
        "seafood",
        "dairy",
        "milk",
        "cheese",
        "butter",
        "egg",
        "honey",
        "yogurt",
        "cream",
    ),
    "low-salt": ("salted", "brined", "cured", "pickled", "heavily-salted"),
    "diabetic-friendly": ("high-sugar", "sugary", "sweetened", "syrup", "candy", "dessert"),
    "gluten-free": ("wheat", "barley", "rye", "bread", "pasta", "flour", "gluten"),
}

# Tokens on the food that positively satisfy a recipient need.
SATISFYING_TOKENS: Final[dict[str, tuple[str, ...]]] = {
    # KB: Halal allows "Halal meat, vegetarian, seafood".
    "halal": ("halal", "certified-halal", "vegetarian", "vegan"),
    "vegetarian": ("vegetarian", "vegan"),
    "vegan": ("vegan",),
    "low-salt": ("low-salt", "lightly-seasoned", "fresh"),
    "diabetic-friendly": ("diabetic-friendly", "low-sugar", "unsweetened"),
    # KB: "Rice, naturally gluten-free dishes" are allowed.
    "gluten-free": ("gluten-free", "rice"),
}

# KB "Allergen handling": common allergens to flag.
COMMON_ALLERGENS: Final[tuple[str, ...]] = (
    "nuts",
    "peanuts",
    "shellfish",
    "eggs",
    "milk",
    "soy",
    "wheat",
    "sesame",
)

# --- Impact formulas ---------------------------------------------------------
# KB "Impact formulas". Currency default is 3.0 units per meal when unspecified;
# this prototype is Riyadh-focused, so units are reported as SAR.
COST_PER_MEAL_SAR: Final[float] = 3.0
CO2_KG_PER_MEAL: Final[float] = 2.5
WATER_LITRES_PER_MEAL: Final[int] = 1000
IMPACT_CURRENCY: Final[str] = "SAR"


def categorize_food(food_type: str) -> str:
    """Map a free-text food description to a KB safe-holding category.

    Safety-first: when a description matches several categories (for example
    "chicken biryani" matches both poultry and rice), the category with the
    shortest room-temperature window wins.
    """
    text = food_type.strip().lower()
    matched: list[str] = [
        category for category, keywords in FOOD_CATEGORY_KEYWORDS.items() if any(word in text for word in keywords)
    ]
    if not matched:
        # Unknown food: fall back to the most restrictive window in the table.
        return "cooked_meat_poultry"

    def window_of(category: str) -> int:
        value = ROOM_TEMP_WINDOW_MINUTES.get(category)
        # Categories with no room-temp window sort last.
        return value if value is not None else 10**6

    return min(matched, key=window_of)
