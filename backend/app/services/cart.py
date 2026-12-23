"""The user's cart. Every change is checked against the food rules before it is saved."""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.domain.eta import eta_minutes
from app.domain.rules import blocked_reasons
from app.errors import Conflict, DomainError, NotFound
from app.models import Cart, CartItem, Dish, User
from app.schemas import CartOut, LineItem
from app.services.catalogue import delivery_problem, distance_to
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
        .options(selectinload(Cart.items).selectinload(CartItem.dish).selectinload(Dish.restaurant))
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def add_item(
    session: Session, user: User, dish_id: str, quantity: int = 1, replace_cart: bool = False
) -> CartOut:
    dish = session.get(Dish, dish_id.strip().upper(), options=[selectinload(Dish.restaurant)])
    if dish is None:
        raise NotFound("dish_not_found", f"There is no dish '{dish_id}'.")
    _check_quantity(quantity)
    if problem := dish_problem(user, dish):
        raise DomainError("dish_not_allowed", problem)
    if problem := delivery_problem(dish.restaurant, distance_to(user, dish.restaurant)):
        raise DomainError("restaurant_unavailable", problem)

    cart = lock_cart(session, user)
    if cart.items and cart.items[0].dish.restaurant_id != dish.restaurant_id:
        if not replace_cart:
            raise Conflict(
                "different_restaurant",
                f"The cart has items from {cart.items[0].dish.restaurant.name}. One order can only "
                "have one restaurant. Ask the user, then use replace_cart to start a new cart.",
            )
        cart.items.clear()

    existing = next((item for item in cart.items if item.dish_id == dish.id), None)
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
    item = next((item for item in cart.items if item.dish_id == wanted), None)
    if item is None:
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
    cart = lock_cart(session, user)
    cart.items.clear()
    session.flush()
    return cart_out(cart, user)


# ---------- helpers ----------


def _check_quantity(quantity: int) -> None:
    if not 1 <= quantity <= MAX_QUANTITY:
        raise DomainError("bad_quantity", f"Quantity must be between 1 and {MAX_QUANTITY}.")


def dish_problem(user: User, dish: Dish) -> str | None:
    if reasons := blocked_reasons(dish, diner_of(user)):
        return (
            f"{dish.name} cannot be ordered by this user: it {' and '.join(reasons)}. "
            "This rule comes from their saved profile and cannot be overridden here."
        )
    return None


def cart_problems(cart: Cart, user: User) -> list[str]:
    """Checked again at preview and at order time: the profile or restaurant may have changed."""
    if not cart.items:
        return []
    restaurant = cart.items[0].dish.restaurant
    problems = [dish_problem(user, item.dish) for item in cart.items]
    problems.append(delivery_problem(restaurant, distance_to(user, restaurant)))
    return [problem for problem in problems if problem]


def line_items(cart: Cart) -> list[LineItem]:
    return [
        LineItem(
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
        problems=cart_problems(cart, user),
    )
