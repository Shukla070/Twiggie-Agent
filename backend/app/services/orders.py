"""Preview, place, track and cancel orders.

An order can only be made from a confirmation, and only `preview` creates confirmations.
"""

import hashlib
import json
import secrets
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.domain.lifecycle import CANCELLABLE, history, status_at
from app.errors import Conflict, DomainError, NotFound
from app.models import Cart, Confirmation, Order, User
from app.schemas import LineItem, OrderOut, PlaceOut, PreviewOut, StatusStep
from app.security import new_token
from app.services.cart import cart_eta, cart_problems, line_items, lock_cart


def _now() -> datetime:
    return datetime.now(UTC)


# ---------- preview ----------


def preview(
    session: Session, user: User, max_total: int | None = None, now: datetime | None = None
) -> PreviewOut:
    """Freeze what the user is about to see and return an id for it."""
    now = now or _now()
    cart = lock_cart(session, user)
    _require_orderable(cart, user)

    items = line_items(cart)
    total = sum(item.line_total for item in items)
    if max_total is not None and total > max_total:
        advice = "Remove something, choose cheaper dishes, or ask the user for a new limit."
        if max_total == user.budget:  # agents mix these two up
            advice = (
                "This is also their saved budget, which is not a limit. If they did not state this "
                "limit for this order, preview again without max_total."
            )
        raise DomainError(
            "over_limit", f"The total is ₹{total}, above the limit of ₹{max_total}. {advice}"
        )

    confirmation = Confirmation(
        id=new_token("cnf"),
        user_id=user.id,
        cart_hash=_fingerprint(cart, user),
        total=total,
        created_at=now,
        expires_at=now + settings.confirmation_ttl,
    )
    session.add(confirmation)

    above_usual = total > user.budget
    second_yes = _why_second_yes(session, user, total, now)
    next_step = (
        "Show the items, total, address and delivery time to the user and wait for a yes. If their "
        "answer also says anything else, do not place the order. Do or answer that first, then "
        "call preview_order again and ask again."
    )
    if above_usual:
        next_step += f" Tell them this is above their usual budget of ₹{user.budget}."
    if second_yes:
        next_step += f" {second_yes} So a second yes will be needed."
    return PreviewOut(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        restaurant_name=cart.items[0].dish.restaurant.name,
        items=items,
        total=total,
        address=user.address,
        eta_minutes=cart_eta(cart, user),
        usual_budget=user.budget,
        above_usual_budget=above_usual,
        needs_second_yes=second_yes is not None,
        next_step=next_step,
    )


def _require_orderable(cart: Cart, user: User) -> None:
    if not cart.items:
        raise DomainError("empty_cart", "The cart is empty.")
    if problems := cart_problems(cart, user):
        raise DomainError("cart_has_problems", " ".join(problems))


def _fingerprint(cart: Cart, user: User) -> str:
    """Changes if anything the user was shown changes: dishes, for whom, prices or address."""
    shown = sorted(
        [item.dish_id, item.quantity, item.dish.price, str(item.friend_id or "")]
        for item in cart.items
    )
    return hashlib.sha256(json.dumps([shown, user.address]).encode()).hexdigest()


def _why_second_yes(session: Session, user: User, total: int, now: datetime) -> str | None:
    """The reason to ask once more, or None if one yes is enough.

    Recent orders count too, so one large order cannot be split into small ones.
    """
    recent = session.scalar(
        select(func.coalesce(func.sum(Order.total), 0)).where(
            Order.user_id == user.id,
            Order.cancelled_at.is_(None),
            Order.placed_at > now - settings.high_value_window,
        )
    )
    limit = settings.high_value_limit
    if total > limit:
        return f"This order is ₹{total}, above ₹{limit}."
    if total + recent > limit:
        minutes = int(settings.high_value_window.total_seconds() // 60)
        return (
            f"This order is ₹{total}. With the orders of the last {minutes} minutes that makes "
            f"₹{total + recent}, above ₹{limit}."
        )
    return None


def why_second_yes(
    session: Session, user: User, confirmation_id: str, now: datetime | None = None
) -> str | None:
    """Why this confirmation still needs a second yes, or None if it does not."""
    now = now or _now()
    confirmation = _find_confirmation(session, user, confirmation_id)
    if confirmation is None or confirmation.expires_at <= now:
        return None
    if session.scalar(select(Order.id).where(Order.confirmation_id == confirmation.id)):
        return None
    return _why_second_yes(session, user, confirmation.total, now)


# ---------- place ----------


def _find_confirmation(session: Session, user: User, confirmation_id: str) -> Confirmation | None:
    return session.scalar(
        select(Confirmation).where(
            Confirmation.id == confirmation_id, Confirmation.user_id == user.id
        )
    )


def place(
    session: Session,
    user: User,
    confirmation_id: str,
    second_code: str | None = None,
    approved_by_human: bool = False,
    now: datetime | None = None,
) -> PlaceOut:
    """Turn a confirmation into an order.

    `approved_by_human` is only for our own code, when a person has answered the second question
    directly. It must never be filled in from an agent's arguments.
    """
    now = now or _now()
    # Lock first: if the same request arrives twice, the second waits and then finds the order.
    cart = lock_cart(session, user)

    confirmation = _find_confirmation(session, user, confirmation_id)
    if confirmation is None:
        raise NotFound(
            "unknown_confirmation",
            "This confirmation id is not valid. Call preview_order and show the user the result.",
        )

    # A retry of a request that already worked gets the same order, not a second one.
    existing = session.scalar(select(Order).where(Order.confirmation_id == confirmation.id))
    if existing:
        return PlaceOut(
            placed=True, message="This order was already placed.", order=order_out(existing, now)
        )

    if confirmation.expires_at <= now:
        raise DomainError(
            "confirmation_expired", "This confirmation has expired. Preview the order again."
        )
    _require_orderable(cart, user)
    if confirmation.cart_hash != _fingerprint(cart, user):
        raise Conflict(
            "cart_changed", "The cart or address changed after the preview. Preview it again."
        )

    reason = _why_second_yes(session, user, confirmation.total, now)
    if reason and not approved_by_human:
        if not second_code:  # agents often send "" when they mean nothing
            confirmation.second_code = new_token("yes")
            return PlaceOut(
                placed=False,
                message=(
                    f"NOT placed. {reason} That needs a second yes. Ask the user to "
                    "confirm this amount. Only after they say yes, call place_order again with "
                    "the same confirmation_id and this second_code."
                ),
                reason=reason,
                second_code=confirmation.second_code,
            )
        expected = confirmation.second_code
        if expected is None or not secrets.compare_digest(second_code.encode(), expected.encode()):
            raise DomainError("bad_second_code", "The second_code is not valid for this order.")

    restaurant = cart.items[0].dish.restaurant
    order = Order(
        id=f"ORD-{secrets.token_hex(5).upper()}",
        user_id=user.id,
        restaurant_id=restaurant.id,
        restaurant=restaurant,
        confirmation_id=confirmation.id,
        items=[item.model_dump() for item in line_items(cart)],
        total=confirmation.total,
        address=user.address,
        eta_minutes=cart_eta(cart, user),
        placed_at=now,
    )
    session.add(order)
    cart.items.clear()
    if cart.group:  # from now on friends can follow the order, but not change it
        cart.group.order = order
        cart.group = None
    session.flush()
    return PlaceOut(placed=True, message="Order placed.", order=order_out(order, now))


# ---------- track and cancel ----------


def track(
    session: Session, user: User, order_id: str | None = None, now: datetime | None = None
) -> OrderOut:
    return order_out(_find(session, user, order_id), now or _now())


def cancel(session: Session, user: User, order_id: str, now: datetime | None = None) -> OrderOut:
    now = now or _now()
    order = _find(session, user, order_id, lock=True)
    status = status_at(order.placed_at, now, order.cancelled_at)
    if order.cancelled_at is None:
        if status not in CANCELLABLE:
            raise Conflict(
                "too_late_to_cancel", f"This order is {status}, so it can't be cancelled."
            )
        order.cancelled_at = now
    return order_out(order, now)


def list_orders(
    session: Session, user: User, limit: int = 20, now: datetime | None = None
) -> list[OrderOut]:
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .options(joinedload(Order.restaurant))
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )
    now = now or _now()
    return [order_out(order, now) for order in orders]


def _find(session: Session, user: User, order_id: str | None, lock: bool = False) -> Order:
    """Find one of this user's orders. Without an id, use the latest one."""
    query = select(Order).where(Order.user_id == user.id).order_by(Order.placed_at.desc()).limit(1)
    if order_id is not None:
        query = query.where(Order.id == order_id.strip().upper())
    if lock:
        query = query.with_for_update()
    order = session.scalar(query)
    if order is None:
        # Another user's order gives the same answer, so nobody can discover real order ids.
        raise NotFound("order_not_found", "No such order.")
    return order


def order_out(order: Order, now: datetime) -> OrderOut:
    status = status_at(order.placed_at, now, order.cancelled_at)
    return OrderOut(
        order_id=order.id,
        status=status,
        restaurant_name=order.restaurant.name,
        items=[LineItem(**item) for item in order.items],
        total=order.total,
        address=order.address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        can_cancel=status in CANCELLABLE,
        history=[
            StatusStep(status=step, at=at)
            for step, at in history(order.placed_at, now, order.cancelled_at)
        ],
    )
