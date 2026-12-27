"""The user's cart. Every change is checked against the food rules before it is saved."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.domain.eta import eta_minutes
from app.domain.rules import blocked_reasons
from app.errors import Conflict, DomainError, NotFound
from app.models import Cart, CartItem, Dish, Friend, User
from app.schemas import CartOut, LineItem
from app.services.catalogue import delivery_problem, distance_to, is_called
from app.services.users import diner_of

MAX_QUANTITY = 20


def lock_cart(session: Session, user: User) -> Cart:
    """Load the user's cart and hold its row until the transaction ends.

    A second request from the same user waits here, so two requests can never change or order
    the same cart at the same moment.
    """
    session.execute(insert(Cart).values(user_id=user.id).on_conflict_do_nothing())
    return session.scalars(
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(
            selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant),
            selectinload(Cart.items).selectinload(CartItem.friend),
        )
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def add_item(
    session: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    dish_name: str = "",
) -> CartOut:
    """`dish_name` works like a check digit: an agent that mixed up two ids is stopped here."""
    dish = session.get(Dish, dish_id.strip().upper(), options=[selectinload(Dish.restaurant)])
    if dish is None:
        raise NotFound("dish_not_found", f"There is no dish '{dish_id}'.")
    if not is_called(dish, dish_name):
        raise Conflict(
            "wrong_dish",
            f"{dish.id} is '{dish.name}', not '{dish_name}'. Nothing was added. "
            f"Search for '{dish_name}' and use the id from the result.",
        )
    _check_quantity(quantity)
    if problem := dish_problem(user, dish):
        raise DomainError("dish_not_allowed", problem)
    if problem := delivery_problem(dish.restaurant, distance_to(user, dish.restaurant)):
        raise DomainError("restaurant_unavailable", problem)

    cart = lock_cart(session, user)
    if cart.group and cart.group.restaurant_id != dish.restaurant_id:
        raise Conflict(
            "group_restaurant",
            f"Friends are choosing dishes from {cart.group.restaurant.name}. To order from another "
            "restaurant, the user must first stop the group order on the web page.",
        )
    if replace_cart:
        for item in [item for item in cart.items if item.friend_id is None]:
            cart.items.remove(item)
        session.flush()  # delete now, or adding the same dish again would clash with the old row
    if cart.items and cart.items[0].dish.restaurant_id != dish.restaurant_id:
        raise Conflict(
            "different_restaurant",
            f"The cart has items from {cart.items[0].dish.restaurant.name}. One order can only "
            "have one restaurant. Ask the user, then use replace_cart to start a new cart.",
        )

    existing = _own_item(cart, dish.id)
    if existing:
        _check_quantity(existing.quantity + quantity)
        existing.quantity += quantity
    else:
        cart.items.append(CartItem(dish_id=dish.id, dish=dish, quantity=quantity))
    session.flush()
    return cart_out(cart, user)


def set_quantity(session: Session, user: User, dish_id: str, quantity: int) -> CartOut:
    """Change how many of a dish are in the cart. Zero removes it."""
    cart = lock_cart(session, user)
    wanted = dish_id.strip().upper()
    item = _own_item(cart, wanted)
    if item is None:
        if any(item.dish_id == wanted for item in cart.items):
            raise Conflict(
                "chosen_by_a_friend",
                "A friend chose this dish, so only they can change it. The user can remove the "
                "friend from the group order on the web page.",
            )
        raise NotFound("not_in_cart", f"Dish '{dish_id}' is not in the cart.")
    if quantity == 0:
        cart.items.remove(item)
    else:
        _check_quantity(quantity)
        item.quantity = quantity
    session.flush()
    return cart_out(cart, user)


def view(session: Session, user: User) -> CartOut:
    return cart_out(lock_cart(session, user), user)


def clear(session: Session, user: User) -> CartOut:
    """Remove the user's own dishes. What friends chose stays."""
    cart = lock_cart(session, user)
    cart.items = [item for item in cart.items if item.friend_id is not None]
    session.flush()
    return cart_out(cart, user)


# ---------- helpers ----------


def _own_item(cart: Cart, dish_id: str) -> CartItem | None:
    return next((i for i in cart.items if i.dish_id == dish_id and i.friend_id is None), None)


def _check_quantity(quantity: int) -> None:
    if not 1 <= quantity <= MAX_QUANTITY:
        raise DomainError("bad_quantity", f"Quantity must be between 1 and {MAX_QUANTITY}.")


def dish_problem(eater: User | Friend, dish: Dish) -> str | None:
    """Always checked for the person who will eat the dish."""
    if reasons := blocked_reasons(dish, diner_of(eater)):
        who = f"friend {eater.number}" if isinstance(eater, Friend) else "this user"
        return (
            f"{dish.name} cannot be ordered by {who}: it {' and '.join(reasons)}. "
            "This rule comes from their saved profile and cannot be overridden here."
        )
    return None


def cart_problems(cart: Cart, user: User) -> list[str]:
    """Checked again at preview and at order time: the profile or restaurant may have changed."""
    if not cart.items:
        return []
    restaurant = cart.items[0].dish.restaurant
    problems = [dish_problem(item.friend or user, item.dish) for item in cart.items]
    problems.append(delivery_problem(restaurant, distance_to(user, restaurant)))
    return [problem for problem in problems if problem]


def line_items(cart: Cart) -> list[LineItem]:
    return [
        LineItem(
            friend=item.friend.number if item.friend else None,
            dish_id=item.dish_id,
            name=item.dish.name,
            quantity=item.quantity,
            unit_price=item.dish.price,
            line_total=item.dish.price * item.quantity,
        )
        for item in cart.items
    ]


def cart_eta(cart: Cart, user: User) -> int:
    """Dishes cook at the same time, so the slowest one decides."""
    slowest = max(item.dish.prep_minutes for item in cart.items)
    return eta_minutes(slowest, distance_to(user, cart.items[0].dish.restaurant))


def cart_out(cart: Cart, user: User) -> CartOut:
    items = line_items(cart)
    total = sum(item.line_total for item in items)
    restaurant = cart.items[0].dish.restaurant if cart.items else None
    return CartOut(
        restaurant_id=restaurant.id if restaurant else None,
        restaurant_name=restaurant.name if restaurant else None,
        items=items,
        total=total,
        eta_minutes=cart_eta(cart, user) if cart.items else None,
        usual_budget=user.budget,
        above_usual_budget=total > user.budget,
        friends_can_choose=cart.group is not None,
        problems=cart_problems(cart, user),
    )
