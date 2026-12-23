"""Food safety rules: which dishes a person may order.

These are pure functions (no database, no network), so every caller applies exactly the
same rules and they are easy to test.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Diet(StrEnum):
    NONVEG = "nonveg"
    EGGETARIAN = "eggetarian"
    VEG = "veg"
    JAIN = "jain"


# From least to most strict. Each diet allows a subset of what the one before it allows.
STRICTNESS = [Diet.NONVEG, Diet.EGGETARIAN, Diet.VEG, Diet.JAIN]

ALLERGENS = frozenset({"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"})

DIET_ALIASES = {
    "non_veg": Diet.NONVEG,
    "non_vegetarian": Diet.NONVEG,
    "nonvegetarian": Diet.NONVEG,
    "vegetarian": Diet.VEG,
    "egg": Diet.EGGETARIAN,
    "eggitarian": Diet.EGGETARIAN,
}

# "nuts" is ambiguous, so it means both kinds. Being too careful is the safe mistake.
ALLERGEN_ALIASES = {
    "nut": {"peanut", "tree_nut"},
    "groundnut": {"peanut"},
    "cashew": {"tree_nut"},
    "almond": {"tree_nut"},
    "milk": {"dairy"},
    "lactose": {"dairy"},
    "wheat": {"gluten"},
    "soya": {"soy"},
    "prawn": {"shellfish"},
    "shrimp": {"shellfish"},
    "crab": {"shellfish"},
}


class DishLike(Protocol):
    veg_type: str
    jain_friendly: bool
    allergens: list[str]


@dataclass(frozen=True)
class Diner:
    """What one person can and cannot eat."""

    diet: Diet
    allergens: frozenset[str] = frozenset()

    def tightened(self, diet: Diet | None = None, avoid: Iterable[str] = ()) -> "Diner":
        """Add restrictions for one request. It can never remove a restriction."""
        stricter = max(self.diet, diet or self.diet, key=STRICTNESS.index)
        return Diner(stricter, self.allergens | frozenset(avoid))


def _slug(text: str) -> str:
    return text.strip().lower().replace("-", "_").replace(" ", "_")


def parse_diet(text: object) -> Diet:
    """Read a diet from outside, such as "Vegetarian". Agents sometimes send ["veg"]."""
    if isinstance(text, list) and len(text) == 1:
        text = text[0]
    slug = _slug(str(text))
    if slug in DIET_ALIASES:
        return DIET_ALIASES[slug]
    try:
        return Diet(slug)
    except ValueError:
        raise ValueError(f"Unknown diet '{text}'. Use one of: {', '.join(Diet)}.") from None


def parse_allergens(names: Iterable[str]) -> list[str]:
    """Normalise allergen names. An unknown name is an error: ignoring it could hurt someone."""
    found: set[str] = set()
    for name in names:
        slug = _slug(name)
        singular = slug.removesuffix("s")
        if slug in ALLERGENS:
            found.add(slug)
        elif singular in ALLERGENS:
            found.add(singular)
        elif slug in ALLERGEN_ALIASES or singular in ALLERGEN_ALIASES:
            found |= ALLERGEN_ALIASES.get(slug) or ALLERGEN_ALIASES[singular]
        else:
            raise ValueError(
                f"Unknown allergen '{name}'. Use any of: {', '.join(sorted(ALLERGENS))}."
            )
    return sorted(found)


def blocked_reasons(dish: DishLike, diner: Diner) -> list[str]:
    """Say why this diner must not get this dish. An empty list means it is safe."""
    reasons = [
        f"contains {allergen.replace('_', ' ')}"
        for allergen in sorted(diner.allergens.intersection(dish.allergens))
    ]

    if dish.veg_type == "nonveg" and diner.diet != Diet.NONVEG:
        reasons.append(f"is non-vegetarian ({diner.diet} diet)")
    elif dish.veg_type == "egg" and diner.diet in (Diet.VEG, Diet.JAIN):
        reasons.append(f"contains egg ({diner.diet} diet)")
    elif diner.diet == Diet.JAIN and not dish.jain_friendly:
        reasons.append("is not Jain-friendly")

    return reasons
