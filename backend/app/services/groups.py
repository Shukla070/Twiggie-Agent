"""Group orders: friends add dishes to the host's cart through a shared link.

There is still one cart, one preview and one yes, and all three belong to the host. A friend can
only add dishes that are safe for that friend, and can never order, see the address or change what
others chose.
"""

import secrets
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.domain.lifecycle import status_at
from app.errors import Conflict, DomainError, NotFound, Unauthorized
from app.models import Cart, CartItem, Dish, Friend, Group, User
from app.schemas import (
    FriendIn,
    FriendOut,
    GroupLine,
    GroupOut,
    HostGroupOut,
    LineItem,
    MenuOut,
    YouOut,
)
from app.security import hash_token, new_token
from app.services import catalogue
from app.services.cart import dish_problem, line_items, lock_cart

MAX_FRIENDS = 10
MAX_DISHES_PER_FRIEND = 10
GROUPS_TO_SHOW = 20


# ---------- the host ----------


def start(session: Session, host: User) -> Group:
    """Open the cart for friends. If it is already open, this returns the same group."""
    cart = lock_cart(session, host)
    if cart.group is None:
        if not cart.items:
            raise DomainError(
                "empty_cart",
                "Add a dish to the cart first. It decides which restaurant the group orders from.",
            )
        cart.group = Group(
            code=secrets.token_hex(16),
            host_id=host.id,
            restaurant_id=cart.items[0].dish.restaurant_id,
        )
        session.flush()
    return cart.group


def list_for_host(session: Session, host: User) -> list[HostGroupOut]:
    """The open group and those already ordered, so that the page can show the names."""
    groups = session.scalars(
        select(Group)
        .where(Group.host_id == host.id)
        .options(selectinload(Group.friends))
        .order_by(Group.created_at.desc())
        .limit(GROUPS_TO_SHOW)
    )
    return [
        HostGroupOut(
            code=group.code,
            order_id=group.order_id,
            friends=[FriendOut.model_validate(friend) for friend in group.friends],
        )
        for group in groups
    ]


def stop(session: Session, host: User) -> None:
    """Switch the link off and take the friends' dishes out. The host's own dishes stay."""
    cart = lock_cart(session, host)
    if cart.group is None:
        return
    group, cart.group = cart.group, None
    cart.items = [item for item in cart.items if item.friend_id is None]
    session.flush()
    session.delete(group)


def remove_friend(session: Session, host: User, number: int) -> None:
    cart = lock_cart(session, host)
    friends = cart.group.friends if cart.group else []
    friend = next((friend for friend in friends if friend.number == number), None)
    if friend is None:
        raise NotFound("friend_not_found", f"There is no friend {number} in this group.")
    _remove(session, cart, friend)


# ---------- a friend with the link ----------


def join(session: Session, code: str, data: FriendIn) -> str:
    """Add a friend and return their token. Only that token can change what this friend chose."""
    group, _ = _open(session, code)
    if len(group.friends) >= MAX_FRIENDS:
        raise Conflict("group_full", f"This group already has {MAX_FRIENDS} friends.")
    token = new_token("frd")
    session.add(
        Friend(
            group_code=group.code,
            number=max((friend.number for friend in group.friends), default=0) + 1,
            token_hash=hash_token(token),
            **data.model_dump(),
        )
    )
    return token


def view(session: Session, code: str, token: str | None, now: datetime | None = None) -> GroupOut:
    """What friends may see: who chose what. Never the address, or the allergies of others."""
    group, cart = _lock(session, code)
    order, you = group.order, _friend(group, token)
    lines = [LineItem(**item) for item in order.items] if order else line_items(cart)
    status = (
        status_at(order.placed_at, now or datetime.now(UTC), order.cancelled_at) if order else None
    )
    host_name = group.host.name.split()[0]
    names = {None: host_name, **{friend.number: friend.name for friend in group.friends}}
    return GroupOut(
        host_name=host_name,
        restaurant_name=group.restaurant.name,
        order_status=status,
        you=YouOut.model_validate(you) if you else None,
        lines=[
            GroupLine(
                person=names[line.friend],
                yours=you is not None and line.friend == you.number,
                **line.model_dump(),
            )
            for line in lines
        ],
    )


def menu(session: Session, code: str, token: str | None) -> MenuOut:
    """The menu for this friend: their diet and allergies, but the address of the host."""
    group = _find(session, code)
    friend = _must_be_friend(group, token)
    return catalogue.get_menu(session, group.host, group.restaurant_id, eater=friend)


def choose(session: Session, code: str, token: str | None, dish_id: str, quantity: int) -> None:
    """Set how many of a dish this friend wants. Zero removes it."""
    group, cart = _open(session, code)
    friend = _must_be_friend(group, token)
    dish = session.get(Dish, dish_id.strip().upper())
    if dish is None or dish.restaurant_id != group.restaurant_id:
        raise NotFound("dish_not_found", f"There is no dish '{dish_id}' at this restaurant.")

    mine = {item.dish_id: item for item in cart.items if item.friend_id == friend.id}
    item = mine.pop(dish.id, None)
    if quantity == 0:
        if item:
            cart.items.remove(item)
        return

    if quantity < 0 or quantity + sum(i.quantity for i in mine.values()) > MAX_DISHES_PER_FRIEND:
        raise DomainError(
            "bad_quantity", f"Each friend can choose up to {MAX_DISHES_PER_FRIEND} dishes."
        )
    if problem := dish_problem(friend, dish):
        raise DomainError("dish_not_allowed", problem)
    km = catalogue.distance_to(group.host, dish.restaurant)
    if problem := catalogue.delivery_problem(dish.restaurant, km):
        raise DomainError("restaurant_unavailable", problem)
    if item:
        item.quantity = quantity
    else:
        cart.items.append(CartItem(dish=dish, friend=friend, quantity=quantity))


def leave(session: Session, code: str, token: str | None) -> None:
    group, cart = _open(session, code)
    _remove(session, cart, _must_be_friend(group, token))


# ---------- helpers ----------


def _find(session: Session, code: str) -> Group:
    group = session.get(
        Group,
        code,
        options=[
            joinedload(Group.host),
            joinedload(Group.restaurant),
            joinedload(Group.order),
            selectinload(Group.friends),
        ],
        populate_existing=True,
    )
    if group is None:
        raise NotFound(
            "group_not_found", "This link is not active any more. Ask your friend for a new one."
        )
    return group


def _lock(session: Session, code: str) -> tuple[Group, Cart]:
    """Lock the host's cart. An order or another friend then has to wait for us.

    The group is read again after the lock, because it may have changed while we waited.
    """
    cart = lock_cart(session, _find(session, code).host)
    return _find(session, code), cart


def _open(session: Session, code: str) -> tuple[Group, Cart]:
    group, cart = _lock(session, code)
    if cart.group_code != code:
        raise Conflict("group_closed", "This group order was already placed.")
    return group, cart


def _friend(group: Group, token: str | None) -> Friend | None:
    wanted = hash_token(token) if token else None
    return next((friend for friend in group.friends if friend.token_hash == wanted), None)


def _must_be_friend(group: Group, token: str | None) -> Friend:
    friend = _friend(group, token)
    if friend is None:
        raise Unauthorized("not_in_group", "Please join this group order first.")
    return friend


def _remove(session: Session, cart: Cart, friend: Friend) -> None:
    cart.items = [item for item in cart.items if item.friend_id != friend.id]
    session.flush()
    session.delete(friend)
