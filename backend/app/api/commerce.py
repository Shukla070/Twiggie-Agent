"""Restaurants, cart and orders. Thin on purpose: the rules live in app/services."""

import asyncio
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Query
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.api.deps import CurrentUser, DbSession
from app.db import SessionLocal
from app.domain.lifecycle import FINISHED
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


@router.get("/orders/{order_id}/events")
async def follow_order(order_id: str, user: CurrentUser) -> StreamingResponse:
    """Sends the order as a server-sent event now and after every change, until it is finished."""

    def read() -> OrderOut:
        with SessionLocal() as session:
            return orders.track(session, user, order_id)

    order = await run_in_threadpool(read)  # an unknown order is a normal 404, not a broken stream

    async def changes() -> AsyncIterator[str]:
        latest = order
        yield f"data: {latest.model_dump_json()}\n\n"
        while latest.status not in FINISHED:
            await asyncio.sleep(1)
            now = await run_in_threadpool(read)
            if now.status != latest.status:
                yield f"data: {now.model_dump_json()}\n\n"
            latest = now

    return StreamingResponse(
        changes(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, session: DbSession, user: CurrentUser) -> OrderOut:
    return orders.cancel(session, user, order_id)
