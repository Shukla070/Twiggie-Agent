"""Searching restaurants and reading menus, always through the user's food rules."""

import re
from collections import Counter

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.domain.eta import MAX_DELIVERY_KM, distance_km, eta_minutes
from app.domain.rules import blocked_reasons
from app.errors import NotFound
from app.models import Dish, Friend, Restaurant, User
from app.schemas import (
    BlockedDish,
    DishOut,
    MenuOut,
    RestaurantOut,
    SearchFilters,
    SearchHit,
    SearchOut,
)
from app.services.users import diner_of

TOP_DISHES = 5
BLOCKED_EXAMPLES = 5


# ---------- turning rows into output ----------


def distance_to(user: User, restaurant: Restaurant) -> float:
    return distance_km(user.lat, user.lng, restaurant.lat, restaurant.lng)


def restaurant_out(restaurant: Restaurant, km: float) -> RestaurantOut:
    """Our own summary replaces the restaurant's description, which may hold an injection."""
    return RestaurantOut(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        summary=f"{restaurant.cuisine} restaurant in {restaurant.city}, rated {restaurant.rating}",
        rating=restaurant.rating,
        price_band=restaurant.price_band,
        is_open=restaurant.is_open,
        open_hours=restaurant.open_hours,
        distance_km=round(km, 1),
    )


def dish_out(dish: Dish, km: float) -> DishOut:
    return DishOut(
        id=dish.id,
        name=dish.name,
        price=dish.price,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens,
        rating=dish.rating,
        eta_minutes=eta_minutes(dish.prep_minutes, km),
    )


# ---------- matching text ----------


def _words(text: str) -> set[str]:
    """Lower-case words without a plural 's', so 'biryanis' matches 'Biryani'."""
    return {word.removesuffix("s") for word in re.findall(r"[a-z0-9]+", text.lower())}


def dish_words(name: str) -> set[str]:
    """Without the size in brackets: 'Aloo Paratha (Combo)' is about aloo and paratha."""
    return _words(name.partition("(")[0])


def is_called(dish: Dish, name: str) -> bool:
    """Part of the name is enough, and the size in brackets does not matter."""
    said, real = dish_words(name), dish_words(dish.name)
    return said <= real or real <= said


# Words agents add to a query that are not part of any dish name. Spice has its own filter.
# "vegan" must not be here: ignoring it would offer dishes with dairy as if they were vegan.
FILLER = _words(
    "a an some something any food dish meal spicy mild good best cheap vegetarian "
    "breakfast brunch lunch dinner snack tiffin light filling tasty quick for the"
)


def _text_matches(restaurants: list[Restaurant], query: str) -> tuple[list[Dish], bool]:
    """Find dishes for a query, and say if they match it fully or are only similar.

    The most specific meaning is tried first.

    Order matters: 'dosa' must find dosas, not every dish at 'Dosa Junction', which in this
    dataset is a dessert shop.
    """
    wanted = _words(query) - FILLER
    if not wanted and re.search(r"[^\W\d_a-zA-Z]", query):
        return [], False  # another alphabet, such as "डोसा". It must not mean "any food".
    if not wanted:
        return [dish for r in restaurants for dish in r.dishes], True

    exact = [
        r for r in restaurants if _words(query) == _words(r.name) or query.strip().upper() == r.id
    ]
    if exact:
        return [dish for r in exact for dish in r.dishes], True

    overlap = {
        dish: len(wanted & _words(f"{dish.name} {r.cuisine}"))
        for r in restaurants
        for dish in r.dishes
    }
    best = max(overlap.values(), default=0)
    if best == len(wanted):
        return [dish for dish, count in overlap.items() if count == best], True

    by_restaurant = [dish for r in restaurants if wanted <= _words(r.name) for dish in r.dishes]
    if by_restaurant:
        return by_restaurant, True

    # Nothing has every word. "Paneer biryani" where there is none finds paneer and biryani dishes.
    return [dish for dish, count in overlap.items() if count == best > 0], False


# ---------- public functions ----------


def search(session: Session, user: User, filters: SearchFilters) -> SearchOut:
    # A city has about 500 dishes, so we load them and filter in Python. That keeps the food
    # rules in one place (domain/rules.py) instead of a second copy written in SQL.
    restaurants = list(
        session.scalars(
            select(Restaurant)
            .where(Restaurant.city == user.city)
            .options(selectinload(Restaurant.dishes))
            .order_by(Restaurant.id)
        )
    )
    if filters.cuisine:
        cuisine = _words(filters.cuisine) - FILLER
        restaurants = [r for r in restaurants if cuisine <= _words(r.cuisine)]

    candidates, exact_match = _text_matches(restaurants, filters.query or "")

    diner = diner_of(user).tightened(filters.diet, filters.avoid_allergens)
    km = {r.id: distance_to(user, r) for r in restaurants}
    removed: Counter[str] = Counter()
    blocked: dict[str, BlockedDish] = {}
    matches: dict[str, list[DishOut]] = {}

    for dish in candidates:
        restaurant = dish.restaurant
        out = dish_out(dish, km[restaurant.id])
        reasons = blocked_reasons(dish, diner)
        if reasons:
            removed["not safe for this user's diet or allergies"] += 1
            blocked.setdefault(dish.name, BlockedDish(id=dish.id, name=dish.name, reasons=reasons))
        elif not restaurant.is_open:
            removed["from a closed restaurant"] += 1
        elif km[restaurant.id] > MAX_DELIVERY_KM:
            removed["too far away to deliver"] += 1
        elif filters.max_price is not None and out.price > filters.max_price:
            removed[f"above ₹{filters.max_price}"] += 1
        elif filters.min_rating is not None and restaurant.rating < filters.min_rating:
            removed[f"from a restaurant rated below {filters.min_rating}"] += 1
        elif filters.min_spice is not None and out.spice_level < filters.min_spice:
            removed["not spicy enough"] += 1
        elif filters.max_spice is not None and out.spice_level > filters.max_spice:
            removed["too spicy"] += 1
        elif filters.max_eta_minutes is not None and out.eta_minutes > filters.max_eta_minutes:
            removed[f"slower than {filters.max_eta_minutes} minutes"] += 1
        else:
            matches.setdefault(restaurant.id, []).append(out)

    dish_key = {
        "rating": lambda d: (-d.rating, d.price),
        "price": lambda d: (d.price, -d.rating),
        "price_high": lambda d: (-d.price, -d.rating),
        "eta": lambda d: (d.eta_minutes, -d.rating),
    }[filters.sort_by]
    hits = []
    for restaurant in restaurants:
        if dishes := matches.get(restaurant.id):
            dishes.sort(key=dish_key)
            hits.append(
                SearchHit(
                    restaurant=restaurant_out(restaurant, km[restaurant.id]),
                    matching_dishes=len(dishes),
                    top_dishes=dishes[:TOP_DISHES],
                )
            )
    if filters.sort_by == "rating":
        hits.sort(key=lambda h: -h.restaurant.rating)
    else:
        hits.sort(key=lambda h: dish_key(h.top_dishes[0]))

    message = _explain(len(candidates), sum(map(len, matches.values())), removed, user.city)
    if candidates and not exact_match:
        message = f"No exact match for '{filters.query}', only similar dishes. {message}"
    return SearchOut(
        results=hits[: filters.limit],
        restaurants_found=len(hits),
        exact_match=exact_match and bool(candidates),
        message=message,
        blocked_examples=list(blocked.values())[:BLOCKED_EXAMPLES],
    )


def _explain(candidates: int, matched: int, removed: Counter[str], city: str) -> str:
    """Tell the agent why results are missing, so it can offer an honest alternative."""
    if not candidates:
        return f"Nothing in {city} matches that name or cuisine. Names are in English letters."
    text = "No dish fits."
    if matched:
        # Agents saw "allergens: dairy" and refused dishes to people who can eat dairy.
        text = f"{matched} of {candidates} matching dishes fit. All of them are safe for this user."
    if removed:
        parts = ", ".join(f"{count} {reason}" for reason, count in removed.most_common())
        text += f" Removed: {parts}."
    return text


def get_menu(
    session: Session, user: User, restaurant_id: str, eater: Friend | None = None
) -> MenuOut:
    """`restaurant_id` may also be the full name, because that is what people say.

    The food is always delivered to the user, but in a group order a friend may be the one eating.
    """
    wanted = restaurant_id.strip().lower()
    restaurant = session.scalar(
        select(Restaurant)
        .where(or_(func.lower(Restaurant.id) == wanted, func.lower(Restaurant.name) == wanted))
        .options(selectinload(Restaurant.dishes))
    )
    if restaurant is None:
        raise NotFound("restaurant_not_found", f"There is no restaurant '{restaurant_id}'.")

    km = distance_to(user, restaurant)
    diner = diner_of(eater or user)
    dishes, blocked = [], []
    for dish in restaurant.dishes:
        if reasons := blocked_reasons(dish, diner):
            blocked.append(BlockedDish(id=dish.id, name=dish.name, reasons=reasons))
        else:
            dishes.append(dish_out(dish, km))

    problem = delivery_problem(restaurant, km)
    return MenuOut(
        restaurant=restaurant_out(restaurant, km),
        can_order=problem is None and bool(dishes),
        message=problem or f"{len(dishes)} dishes are safe for this user, {len(blocked)} are not.",
        dishes=dishes,
        blocked_dishes=blocked,
    )


def delivery_problem(restaurant: Restaurant, km: float) -> str | None:
    """Why this restaurant cannot deliver to the user, or None if it can."""
    if not restaurant.is_open:
        return f"{restaurant.name} is closed and cannot take orders."
    if km > MAX_DELIVERY_KM:
        return f"{restaurant.name} is in {restaurant.city}, too far away to deliver."
    return None
