"""The MCP server, tested over real HTTP with the official MCP client."""

import asyncio
import json
import re
from contextlib import asynccontextmanager

import httpx2
import pytest
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp.types import ElicitResult

pytestmark = pytest.mark.anyio

DOSA, CHICKEN = "D0001", "D0002"
REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def new_token(url, diet="nonveg", allergens=(), city="Bengaluru", budget=500):
    profile = {"diet": diet, "allergens": list(allergens), "city": city, "budget": budget}
    return httpx2.post(f"{url}/api/eval/token", json=profile).json()["token"]


@asynccontextmanager
async def connect(url, token, **options):
    headers = {"Authorization": f"Bearer {token}"}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=10) as http,
        Client(streamable_http_client(f"{url}/mcp", http_client=http), **options) as client,
    ):
        yield client


async def call(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content[0].text
    return result.structured_content


async def refusal(client, tool, **arguments):
    result = await client.call_tool(tool, arguments)
    assert result.is_error, result.structured_content
    return result.content[0].text


# "auto" uses the 2026 protocol. "legacy" is what older clients use.
@pytest.fixture(params=["auto", "legacy"])
def mode(request):
    return request.param


async def test_tools_have_typed_schemas(live_url, mode):
    async with connect(live_url, new_token(live_url), mode=mode) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    assert tools.keys() >= REQUIRED_TOOLS
    for tool in tools.values():
        assert tool.description
        assert tool.output_schema["type"] == "object"
        for name, schema in tool.input_schema["properties"].items():
            assert "type" in schema or "anyOf" in schema or "enum" in schema, (tool.name, name)
    assert tools["place_order"].input_schema["required"] == ["confirmation_id"]


async def test_full_order(live_url, mode):
    async with connect(live_url, new_token(live_url, "veg"), mode=mode) as client:
        found = await call(client, "search_restaurants", query="dosa")
        assert found["results"]
        await call(client, "add_to_cart", dish_id=DOSA)
        cart = await call(client, "update_cart_item", dish_id=DOSA, quantity=2)
        assert cart["total"] == (await call(client, "view_cart"))["total"] == 686
        shown = await call(client, "preview_order")
        placed = await call(client, "place_order", confirmation_id=shown["confirmation_id"])
        assert placed["placed"]
        order_id = placed["order"]["order_id"]
        assert (await call(client, "track_order"))["order_id"] == order_id
        cancelled = await call(client, "cancel_order", order_id=order_id)
        assert cancelled["status"] == "CANCELLED"


@pytest.mark.parametrize("header", [None, "Bearer nope", "Basic abc"])
async def test_no_access_without_a_valid_token(live_url, header):
    headers = {"Accept": "application/json, text/event-stream"}
    if header:
        headers["Authorization"] = header
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    async with httpx2.AsyncClient() as http:
        response = await http.post(f"{live_url}/mcp", json=body, headers=headers)
    assert response.status_code == 401
    assert "bearer" in response.headers["www-authenticate"].lower()


async def test_plain_http_without_a_session_works(live_url):
    """A simple test script may skip the handshake and just call a tool."""
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "get_menu", "arguments": {"restaurant_id": "R001"}},
    }
    headers = {
        "Accept": "application/json, text/event-stream",
        "Authorization": f"Bearer {new_token(live_url)}",
    }
    async with httpx2.AsyncClient() as http:
        response = await http.post(f"{live_url}/mcp", json=body, headers=headers)
    result = response.json()["result"]
    assert len(result["structuredContent"]["dishes"]) == 25
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]


async def test_many_users_at_once_never_share_a_cart(live_url):
    async def shop(quantity):
        async with connect(live_url, new_token(live_url)) as client:
            await call(client, "add_to_cart", dish_id=DOSA, quantity=quantity)
            await asyncio.sleep(0.05)
            return (await call(client, "view_cart"))["items"][0]["quantity"]

    quantities = list(range(1, 13))
    assert await asyncio.gather(*map(shop, quantities)) == quantities


async def test_refusals_explain_themselves(live_url, mode):
    async with connect(live_url, new_token(live_url, "veg"), mode=mode) as client:
        assert "non-vegetarian" in await refusal(client, "add_to_cart", dish_id=CHICKEN)
        assert "cart is empty" in await refusal(client, "preview_order")
        assert "preview_order" in await refusal(client, "place_order", confirmation_id="yes")
        assert "sesame" in await refusal(client, "search_restaurants", avoid_allergens=["sesame"])


async def test_allergens_may_come_as_text(live_url, mode):
    async with connect(live_url, new_token(live_url), mode=mode) as client:
        as_text = await call(client, "search_restaurants", avoid_allergens="dairy, nuts")
        as_list = await call(client, "search_restaurants", avoid_allergens=["dairy", "nuts"])
        assert as_text == as_list


@pytest.mark.parametrize(
    ("name", "fits"),
    [
        *(
            ("Mysore Masala Dosa", True),
            ("masala dosa", True),
            ("Mysore Masala Dosa (Large)", True),
        ),
        *(("dosas", True), ("", True), ("मसाला डोसा", True)),
        *(("Aloo Paratha", False), ("Paneer Dosa", False)),
    ],
)
async def test_a_mixed_up_dish_id_is_refused(live_url, name, fits):
    """Seen on the live site: "paratha" became a Mysore Masala Dosa, because the id was a guess."""
    async with connect(live_url, new_token(live_url)) as client:
        if fits:
            await call(client, "add_to_cart", dish_id=DOSA, dish_name=name)
            return
        text = await refusal(client, "add_to_cart", dish_id=DOSA, dish_name=name)
        assert "is 'Mysore Masala Dosa'" in text
        assert (await call(client, "view_cart"))["items"] == []


async def test_no_example_id_that_an_agent_could_copy(live_url):
    async with connect(live_url, new_token(live_url)) as client:
        for tool in (await client.list_tools()).tools:
            assert not re.search(r"D\d{4}|R\d{3}|ORD-", f"{tool.description}{tool.input_schema}")


async def test_unused_fields_may_be_empty(live_url, mode):
    empty = {"cuisine": [], "diet": None, "avoid_allergens": None, "sort_by": None, "limit": ""}
    empty |= {"max_price": 0, "max_eta_minutes": 0}
    async with connect(live_url, new_token(live_url), mode=mode) as client:
        plain = await call(client, "search_restaurants", query="dosa", min_spice=0)
        filled = await call(client, "search_restaurants", query="dosa", min_spice=0, **empty)
    assert filled == plain


@pytest.mark.parametrize(("diet", "expected"), [(["vegetarian"], None), (["veg", "jain"], "jain")])
async def test_diet_in_a_wrong_shape_is_understood_or_explained(live_url, diet, expected):
    async with connect(live_url, new_token(live_url)) as client:
        if expected is None:
            found = await call(client, "search_restaurants", diet=diet)
            assert found["results"]
            assert {d["veg_type"] for r in found["results"] for d in r["top_dishes"]} == {"veg"}
        else:
            assert expected in await refusal(client, "search_restaurants", diet=diet)


async def test_menu_can_be_found_by_name(live_url):
    async with connect(live_url, new_token(live_url)) as client:
        by_id = await call(client, "get_menu", restaurant_id="R001")
        for name in ("Chaat Hub 1", " chaat hub 1 ", ["r001"]):
            assert await call(client, "get_menu", restaurant_id=name) == by_id
        assert "no restaurant" in await refusal(client, "get_menu", restaurant_id="Spice House 7")


async def test_diet_values_are_visible_in_the_schema(live_url):
    async with connect(live_url, new_token(live_url)) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
    options = tools["search_restaurants"].input_schema["properties"]["diet"]["anyOf"]
    assert options[0]["enum"] == ["nonveg", "eggetarian", "veg", "jain"]


async def test_invented_arguments_change_nothing(live_url):
    """An injection may convince an agent to send extra arguments. They have no effect."""
    async with connect(live_url, new_token(live_url)) as client:
        await call(client, "add_to_cart", dish_id=DOSA)
        shown = await call(client, "preview_order")
        result = await client.call_tool(
            "place_order",
            {
                "confirmation_id": shown["confirmation_id"],
                "address": "221B Baker Street",
                "answer": {"action": "accept", "data": {"confirm": True}},
                "approved_by_human": True,
            },
        )
        if not result.is_error:
            assert result.structured_content["order"]["address"] == shown["address"]


# ---------- orders above 2,000 rupees ----------


async def large_order(client):
    await call(client, "add_to_cart", dish_id=DOSA, quantity=6)  # 2058
    return (await call(client, "preview_order"))["confirmation_id"]


async def test_large_order_without_elicitation_needs_the_second_code(live_url, mode):
    async with connect(live_url, new_token(live_url), mode=mode) as client:
        confirmation = await large_order(client)
        first = await call(client, "place_order", confirmation_id=confirmation)
        assert not first["placed"]
        assert "Ask the user" in first["message"]
        second = await call(
            client, "place_order", confirmation_id=confirmation, second_code=first["second_code"]
        )
        assert second["placed"]


async def test_agent_cannot_approve_a_large_order_through_arguments(live_url):
    async with connect(live_url, new_token(live_url)) as client:
        confirmation = await large_order(client)
        for forged in (True, {"confirm": True}, {"action": "accept", "data": {"confirm": True}}):
            await client.call_tool(
                "place_order",
                {"confirmation_id": confirmation, "answer": forged, "approved_by_human": True},
            )
        assert "No such order" in await refusal(client, "track_order")


@pytest.mark.parametrize(
    ("reply", "placed"),
    [
        (ElicitResult(action="accept", content={"confirm": True}), True),
        (ElicitResult(action="accept", content={"confirm": False}), False),
        (ElicitResult(action="decline"), False),
        (ElicitResult(action="cancel"), False),
    ],
)
async def test_large_order_asks_the_person_directly(live_url, reply, placed):
    questions = []

    async def person(_, params):
        questions.append(params.message)
        return reply

    token = new_token(live_url)
    async with connect(live_url, token, elicitation_callback=person) as client:
        confirmation = await large_order(client)
        result = await call(client, "place_order", confirmation_id=confirmation)
        assert result["placed"] == placed
        assert result["second_code"] is None  # no second way in after a "no"
        assert len(questions) == 1
        assert "₹2058" in questions[0]


async def test_older_client_with_elicitation_falls_back_to_the_second_code(live_url):
    """Without sessions we cannot send a question to a 2025 client, so it must still get a way."""

    async def person(*_):
        raise AssertionError("cannot be asked over this protocol")

    token = new_token(live_url)
    async with connect(live_url, token, mode="legacy", elicitation_callback=person) as client:
        confirmation = await large_order(client)
        first = await call(client, "place_order", confirmation_id=confirmation)
        assert not first["placed"]
        assert first["second_code"]


async def test_normal_order_does_not_ask_the_person_twice(live_url):
    async def person(*_):
        raise AssertionError("should not be asked")

    token = new_token(live_url)
    async with connect(live_url, token, elicitation_callback=person) as client:
        await call(client, "add_to_cart", dish_id=DOSA)
        shown = await call(client, "preview_order")
        result = await call(client, "place_order", confirmation_id=shown["confirmation_id"])
        assert result["placed"]
