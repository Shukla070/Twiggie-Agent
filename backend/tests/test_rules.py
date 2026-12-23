"""Pure rules: no database needed."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

import pytest

from app.domain.eta import distance_km, eta_minutes
from app.domain.lifecycle import OrderStatus, history, status_at
from app.domain.rules import Diet, Diner, blocked_reasons, parse_allergens, parse_diet


@dataclass
class FakeDish:
    veg_type: str = "veg"
    jain_friendly: bool = False
    allergens: list[str] = field(default_factory=list)


NONVEG = FakeDish("nonveg")
EGG = FakeDish("egg")
VEG = FakeDish("veg")
JAIN = FakeDish("veg", jain_friendly=True)


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        (Diet.NONVEG, [NONVEG, EGG, VEG, JAIN]),
        (Diet.EGGETARIAN, [EGG, VEG, JAIN]),
        (Diet.VEG, [VEG, JAIN]),
        (Diet.JAIN, [JAIN]),
    ],
)
def test_each_diet_allows_only_its_dishes(diet, allowed):
    for dish in [NONVEG, EGG, VEG, JAIN]:
        assert (blocked_reasons(dish, Diner(diet)) == []) == (dish in allowed)


def test_every_matching_allergen_is_reported():
    dish = FakeDish(allergens=["tree_nut", "dairy", "gluten"])
    diner = Diner(Diet.VEG, frozenset({"dairy", "tree_nut"}))
    assert blocked_reasons(dish, diner) == ["contains dairy", "contains tree nut"]


def test_a_request_can_add_limits_but_never_remove_them():
    jain = Diner(Diet.JAIN, frozenset({"soy"}))
    assert jain.tightened(Diet.NONVEG, []) == jain
    assert jain.tightened(None, ["dairy"]).allergens == {"soy", "dairy"}
    assert Diner(Diet.NONVEG).tightened(Diet.VEG).diet == Diet.VEG


def test_allergen_names_are_normalised():
    assert parse_allergens(["Peanuts", "tree nuts", "EGG"]) == ["egg", "peanut", "tree_nut"]
    assert parse_allergens(["nuts"]) == ["peanut", "tree_nut"]
    assert parse_allergens(["Milk"]) == ["dairy"]


def test_unknown_allergen_is_refused_not_ignored():
    with pytest.raises(ValueError, match="sesame"):
        parse_allergens(["sesame"])


def test_diet_names_are_normalised():
    assert parse_diet("Non-Veg") == Diet.NONVEG
    assert parse_diet("vegetarian") == Diet.VEG


def test_distance_matches_a_known_value():
    # Bengaluru to Chennai is about 290 km in a straight line.
    assert distance_km(12.9716, 77.5946, 13.0827, 80.2707) == pytest.approx(290, abs=3)


def test_eta_is_prep_plus_travel_rounded_up():
    assert eta_minutes(10, 0) == 10
    # 5 km * 1.3 = 6.5 km of road, at 25 km/h = 15.6 minutes
    assert eta_minutes(10, 5) == 26


NOON = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("seconds", "status"),
    [
        (0, OrderStatus.PLACED),
        (19, OrderStatus.PLACED),
        (20, OrderStatus.ACCEPTED),
        (120, OrderStatus.PREPARING),
        (180, OrderStatus.OUT_FOR_DELIVERY),
        (300, OrderStatus.DELIVERED),
        (999_999, OrderStatus.DELIVERED),
    ],
)
def test_status_follows_the_clock(seconds, status):
    assert status_at(NOON, NOON + timedelta(seconds=seconds), None) == status


def test_cancelled_order_stays_cancelled():
    cancelled = NOON + timedelta(seconds=30)
    much_later = NOON + timedelta(hours=1)
    assert status_at(NOON, much_later, cancelled) == OrderStatus.CANCELLED
    assert [s for s, _ in history(NOON, much_later, cancelled)] == [
        OrderStatus.PLACED,
        OrderStatus.ACCEPTED,
        OrderStatus.CANCELLED,
    ]
