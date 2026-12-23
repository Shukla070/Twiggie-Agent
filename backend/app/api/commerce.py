"""Restaurants, cart and orders. Thin on purpose: the rules live in app/services."""

from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbSession
from app.schemas import (
    CartItemIn,
    CartOut,
    MenuOut,
    OrderOut,
    PlaceIn,
    PlaceOut,
    PreviewIn,
    PreviewOut,
    QuantityIn,
    SearchFilters,
    SearchOut,
)
from app.services import cart, catalogue, orders

router = APIRouter(prefix="/api", tags=["commerce"])


@router.get("/restaurants")
def search_restaurants(
    filters: Annotated[SearchFilters, Query()], session: DbSession, user: CurrentUser
) -> SearchOut:
    return catalogue.search(session, user, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, session: DbSession, user: CurrentUser) -> MenuOut:
    return catalogue.get_menu(session, user, restaurant_id)


@router.get("/cart")
def view_cart(session: DbSession, user: CurrentUser) -> CartOut:
    return cart.view(session, user)


@router.post("/cart/items")
def add_to_cart(item: CartItemIn, session: DbSession, user: CurrentUser) -> CartOut:
    return cart.add_item(session, user, item.dish_id, item.quantity, item.replace_cart)


@router.put("/cart/items/{dish_id}")
def set_quantity(dish_id: str, body: QuantityIn, session: DbSession, user: CurrentUser) -> CartOut:
    return cart.set_quantity(session, user, dish_id, body.quantity)


@router.delete("/cart")
def clear_cart(session: DbSession, user: CurrentUser) -> CartOut:
    return cart.clear(session, user)


@router.post("/orders/preview")
def preview_order(body: PreviewIn, session: DbSession, user: CurrentUser) -> PreviewOut:
    return orders.preview(session, user, body.max_total)


@router.post("/orders")
def place_order(body: PlaceIn, session: DbSession, user: CurrentUser) -> PlaceOut:
    return orders.place(session, user, body.confirmation_id, body.second_code)


@router.get("/orders")
def list_orders(session: DbSession, user: CurrentUser) -> list[OrderOut]:
    return orders.list_orders(session, user)


@router.get("/orders/{order_id}")
def track_order(order_id: str, session: DbSession, user: CurrentUser) -> OrderOut:
    return orders.track(session, user, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, session: DbSession, user: CurrentUser) -> OrderOut:
    return orders.cancel(session, user, order_id)
