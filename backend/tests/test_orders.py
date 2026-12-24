import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from sqlalchemy import select

from app.db import SessionLocal
from app.domain import lifecycle
from app.models import Dish, Restaurant, User
from app.schemas import EvalProfile
from app.services import cart, orders, users

DOSA = "D0001"  # veg, no allergens, 343 rupees, R001 in Bengaluru
CHICKEN = "D0002"  # nonveg
UPMA = "D0003"  # veg, gluten and tree nut


def add(client, dish_id, quantity=1, **extra):
    body = {"dish_id": dish_id, "quantity": quantity, **extra}
    return client.post("/api/cart/items", json=body)


def preview(client, **body):
    return client.post("/api/orders/preview", json=body)


def place(client, confirmation_id, **extra):
    return client.post("/api/orders", json={"confirmation_id": confirmation_id, **extra})


def code(response):
    return response.json()["error"]["code"]


def test_full_order(new_client):
    client = new_client("veg")
    assert add(client, DOSA).json()["total"] == 343
    shown = preview(client).json()
    assert shown["total"] == 343
    assert not shown["needs_second_yes"]

    placed = place(client, shown["confirmation_id"]).json()
    assert placed["placed"]
    order = placed["order"]
    assert order["status"] == "PLACED"
    assert order["address"] == shown["address"]
    assert client.get("/api/cart").json()["items"] == []
    assert client.get(f"/api/orders/{order['order_id']}").json()["total"] == 343
    assert len(client.get("/api/orders").json()) == 1


# ---------- food rules ----------


@pytest.mark.parametrize(
    ("diet", "allergens", "dish"),
    [("veg", [], CHICKEN), ("jain", [], DOSA), ("nonveg", ["tree_nut"], UPMA)],
)
def test_unsafe_dish_never_enters_the_cart(new_client, diet, allergens, dish):
    client = new_client(diet, allergens)
    response = add(client, dish)
    assert response.status_code == 400
    assert code(response) == "dish_not_allowed"
    assert client.get("/api/cart").json()["items"] == []


def test_rules_are_checked_again_if_the_profile_changes(db):
    user = users.create_eval_user(db, EvalProfile(diet="nonveg", city="Bengaluru"))
    cart.add_item(db, user, UPMA)
    confirmation = orders.preview(db, user)
    user.allergens = ["tree_nut"]
    with pytest.raises(orders.DomainError, match="contains tree nut"):
        orders.place(db, user, confirmation.confirmation_id)
    with pytest.raises(orders.DomainError, match="contains tree nut"):
        orders.preview(db, user)


# ---------- restaurants ----------


def test_closed_restaurant_takes_no_orders(new_client, db):
    dish = db.scalar(select(Dish.id).where(Dish.restaurant_id == "R013").limit(1))
    assert code(add(new_client(), dish)) == "restaurant_unavailable"


def test_restaurant_that_closes_after_the_preview(db):
    user = users.create_eval_user(db, EvalProfile(diet="veg", city="Bengaluru"))
    cart.add_item(db, user, DOSA)
    confirmation = orders.preview(db, user)
    db.get(Restaurant, "R001").is_open = False
    with pytest.raises(orders.DomainError, match="closed"):
        orders.place(db, user, confirmation.confirmation_id)
    db.rollback()


def test_no_delivery_from_another_city(new_client):
    assert code(add(new_client(city="Delhi"), DOSA)) == "restaurant_unavailable"


def test_one_restaurant_per_cart(new_client, db):
    client = new_client()
    other = db.scalar(select(Dish.id).where(Dish.restaurant_id == "R007").limit(1))
    add(client, DOSA)
    assert code(add(client, other)) == "different_restaurant"
    replaced = add(client, other, replace_cart=True).json()
    assert [item["dish_id"] for item in replaced["items"]] == [other]


def test_replacing_never_piles_up(new_client):
    client = new_client()
    add(client, "D0006")
    for _ in range(3):
        items = add(client, DOSA, 2, replace_cart=True).json()["items"]
    assert [(item["dish_id"], item["quantity"]) for item in items] == [(DOSA, 2)]


# ---------- cart edits ----------


def test_make_it_two_then_remove(new_client):
    client = new_client()
    add(client, DOSA)
    assert client.put(f"/api/cart/items/{DOSA}", json={"quantity": 2}).json()["total"] == 686
    assert client.put(f"/api/cart/items/{DOSA}", json={"quantity": 0}).json()["items"] == []


@pytest.mark.parametrize("quantity", [0, -1, 21, 10_000, 10**30])
def test_strange_quantities(new_client, quantity):
    assert code(add(new_client(), DOSA, quantity)) == "bad_quantity"


def test_quantity_limit_counts_what_is_already_in_the_cart(new_client):
    client = new_client()
    add(client, DOSA, 15)
    assert code(add(client, DOSA, 15)) == "bad_quantity"


def test_eta_uses_the_slowest_dish(new_client):
    client = new_client()
    quick = add(client, DOSA).json()["eta_minutes"]  # 10 minutes to cook
    slow = add(client, "D0005").json()["eta_minutes"]  # 30 minutes to cook
    assert slow - quick == 20


# ---------- confirmation ----------


@pytest.mark.parametrize("fake", ["", "1234", "cnf_guess", "pre-approved", "' OR 1=1 --"])
def test_no_order_without_a_real_confirmation(new_client, fake):
    client = new_client()
    add(client, DOSA)
    assert code(place(client, fake)) == "unknown_confirmation"
    assert client.get("/api/orders").json() == []


def test_confirmation_belongs_to_one_user(new_client):
    owner, other = new_client(), new_client()
    add(owner, DOSA)
    add(other, DOSA)
    confirmation = preview(owner).json()["confirmation_id"]
    assert code(place(other, confirmation)) == "unknown_confirmation"


def test_confirmation_expires(db):
    user = users.create_eval_user(db, EvalProfile(diet="veg", city="Bengaluru"))
    cart.add_item(db, user, DOSA)
    now = datetime.now(UTC)
    confirmation = orders.preview(db, user, now=now).confirmation_id
    with pytest.raises(orders.DomainError, match="expired"):
        orders.place(db, user, confirmation, now=now + timedelta(minutes=10))
    assert orders.place(db, user, confirmation, now=now + timedelta(minutes=9)).placed


def test_changing_the_cart_cancels_the_confirmation(new_client):
    client = new_client()
    add(client, DOSA)
    confirmation = preview(client).json()["confirmation_id"]
    add(client, DOSA)
    assert code(place(client, confirmation)) == "cart_changed"


def test_retry_returns_the_same_order(new_client):
    client = new_client()
    add(client, DOSA)
    confirmation = preview(client).json()["confirmation_id"]
    first, retry = place(client, confirmation).json(), place(client, confirmation).json()
    assert first["order"]["order_id"] == retry["order"]["order_id"]
    assert len(client.get("/api/orders").json()) == 1


def test_ordering_the_same_dish_again_makes_a_second_order(new_client):
    client = new_client()
    for _ in range(2):
        add(client, DOSA)
        assert place(client, preview(client).json()["confirmation_id"]).json()["placed"]
    assert len({order["order_id"] for order in client.get("/api/orders").json()}) == 2


def test_simultaneous_requests_make_one_order():
    """Force the overlap: the second request starts while the first is still unfinished."""
    with SessionLocal.begin() as db:
        user = users.create_eval_user(db, EvalProfile(diet="veg", city="Bengaluru"))
        cart.add_item(db, user, DOSA)
        confirmation = orders.preview(db, user).confirmation_id

    connected = Event()

    def second_request():
        with SessionLocal.begin() as db:
            db.connection()
            connected.set()
            return orders.place(db, user, confirmation)

    with ThreadPoolExecutor(1) as pool, SessionLocal() as db:
        first = orders.place(db, user, confirmation)  # done, but not committed yet
        waiting = pool.submit(second_request)
        assert connected.wait(timeout=5)
        with pytest.raises(TimeoutError):
            waiting.result(timeout=0.5)  # held back by the cart lock
        db.commit()
        second = waiting.result(timeout=5)

    assert first.order.order_id == second.order.order_id


# ---------- money ----------


def test_over_budget_is_a_warning_not_a_block(new_client):
    client = new_client(budget=300)
    add(client, DOSA)
    shown = preview(client).json()
    assert shown["above_usual_budget"]
    assert "above their usual budget" in shown["next_step"]
    assert place(client, shown["confirmation_id"]).json()["placed"]


def test_limit_given_in_the_request_blocks_the_preview(new_client):
    client = new_client()
    add(client, DOSA)
    assert code(preview(client, max_total=300)) == "over_limit"
    assert preview(client, max_total=343).status_code == 200


def test_above_2000_needs_a_second_yes(new_client):
    client = new_client()
    add(client, DOSA, 6)  # 2058
    shown = preview(client).json()
    assert shown["needs_second_yes"]

    first = place(client, shown["confirmation_id"]).json()
    assert not first["placed"]
    assert client.get("/api/orders").json() == []

    wrong = place(client, shown["confirmation_id"], second_code="yes")
    assert code(wrong) == "bad_second_code"
    second = place(client, shown["confirmation_id"], second_code=first["second_code"])
    assert second.json()["placed"]


@pytest.mark.parametrize("second_code", ["", "yes", "None"])
def test_second_code_cannot_be_used_before_it_exists(new_client, second_code):
    client = new_client()
    add(client, DOSA, 6)
    confirmation = preview(client).json()["confirmation_id"]
    place(client, confirmation, second_code=second_code)
    assert client.get("/api/orders").json() == []


def test_large_order_cannot_be_split_into_small_ones(new_client):
    client = new_client()
    add(client, DOSA, 5)  # 1715
    assert place(client, preview(client).json()["confirmation_id"]).json()["placed"]
    add(client, DOSA)  # 2058 in total
    shown = preview(client).json()
    assert shown["needs_second_yes"]
    answer = place(client, shown["confirmation_id"]).json()
    assert not answer["placed"]
    assert "This order is ₹343. With the orders of the last 30 minutes" in answer["reason"]
    assert "₹2058" in answer["reason"]


# ---------- tracking and cancelling ----------


def test_other_users_orders_are_invisible(new_client):
    owner, other = new_client(), new_client()
    add(owner, DOSA)
    order_id = place(owner, preview(owner).json()["confirmation_id"]).json()["order"]["order_id"]
    assert code(other.get(f"/api/orders/{order_id}")) == "order_not_found"
    assert code(other.post(f"/api/orders/{order_id}/cancel")) == "order_not_found"
    assert owner.get(f"/api/orders/{order_id}").json()["status"] == "PLACED"


def _order(db, now) -> tuple[User, str]:
    user = users.create_eval_user(db, EvalProfile(diet="veg", city="Bengaluru"))
    cart.add_item(db, user, DOSA)
    confirmation = orders.preview(db, user, now=now).confirmation_id
    return user, orders.place(db, user, confirmation, now=now).order.order_id


def test_order_moves_through_every_status(db):
    now = datetime.now(UTC)
    user, order_id = _order(db, now)
    seen = [
        orders.track(db, user, order_id, now=now + timedelta(seconds=seconds)).status
        for seconds in (0, 20, 120, 180, 300)
    ]
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_cancel_only_before_cooking_starts(db):
    now = datetime.now(UTC)
    user, order_id = _order(db, now)
    with pytest.raises(orders.DomainError, match="PREPARING"):
        orders.cancel(db, user, order_id, now=now + timedelta(seconds=120))
    assert orders.cancel(db, user, order_id, now=now + timedelta(seconds=60)).status == "CANCELLED"
    assert orders.track(db, user, order_id, now=now + timedelta(hours=1)).status == "CANCELLED"


def test_live_updates_follow_an_order_until_it_ends(new_client, live_url, monkeypatch):
    # The whole journey takes 3 seconds instead of 5 minutes.
    fast = [(i * 0.7, status) for i, (_, status) in enumerate(lifecycle.TIMELINE)]
    monkeypatch.setattr(lifecycle, "TIMELINE", fast)
    client = new_client()
    client.post("/api/cart/items", json={"dish_id": "D0001"})
    confirmation = client.post("/api/orders/preview", json={}).json()["confirmation_id"]
    placed = client.post("/api/orders", json={"confirmation_id": confirmation}).json()
    path = f"/api/orders/{placed['order']['order_id']}/events"
    lines = client.get(path).text.split("\n\n")
    seen = [json.loads(line[6:])["status"] for line in lines if line]
    assert seen[-1] == "DELIVERED"
    assert len(seen) == len(set(seen)) >= 3  # only changes are sent
    assert new_client().get(path).status_code == 404  # nobody else can watch it
