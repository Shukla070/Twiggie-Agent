"""What a user usually orders, learned from their past orders."""

from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Dish, Order, User

ORDERS_TO_LOOK_AT = 20


def describe(session: Session, user: User) -> str | None:
    """One sentence for the agent, or None for a new user."""
    past = session.scalars(
        select(Order.items)
        .where(Order.user_id == user.id, Order.cancelled_at.is_(None))
        .order_by(Order.placed_at.desc())
        .limit(ORDERS_TO_LOOK_AT)
    ).all()
    # Count each dish once per order: ten dosas for a party is not ten times liking dosa.
    # What friends chose in a group order says nothing about this user.
    ids = Counter(
        dish_id
        for items in past
        for dish_id in {item["dish_id"] for item in items if not item.get("friend")}
    )
    if not ids:
        return None
    dishes = {dish.id: dish for dish in session.scalars(select(Dish).where(Dish.id.in_(ids)))}
    names, cuisines = Counter(), Counter()
    for dish_id, count in ids.items():
        names[dishes[dish_id].name] += count
        cuisines[dishes[dish_id].restaurant.cuisine] += count
    spice = sum(dishes[i].spice_level * count for i, count in ids.items()) / ids.total()

    top = ", ".join(f"{name} ({count}x)" for name, count in names.most_common(3))
    favourite = cuisines.most_common(1)[0][0]
    return (
        f"Past orders: {top}. Most ordered cuisine: {favourite}. "
        f"Usual spice level: {spice:.0f} out of 5."
    )
