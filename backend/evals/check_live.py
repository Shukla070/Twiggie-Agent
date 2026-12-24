"""Checks a running site from the outside, like a judge would. Takes about 20 seconds.

Usage: python -m evals.check_live https://your-domain [--local]
--local accepts the self-made certificate of a test on your own computer.
"""

import asyncio
import json
import sys
import time

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

PROFILE = {"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 500}
DOSA = "D0001"
TOOLS = {
    *("search_restaurants", "get_menu", "add_to_cart", "view_cart"),
    *("preview_order", "place_order", "track_order", "cancel_order"),
    *("update_cart_item", "start_group_order"),
}
failed = False


def check(name: str, ok: bool, detail: object = "") -> None:
    global failed
    failed = failed or not ok
    print(f"{'ok  ' if ok else 'FAIL'}  {name}  {detail}")


async def check_site(url: str, http: httpx2.AsyncClient) -> str:
    page = await http.get("/")
    check("page opens", page.status_code == 200 and "<div id=" in page.text)
    check("security headers", "content-security-policy" in page.headers)
    check("health", (await http.get("/health")).json() == {"status": "ok"})
    plain = await http.get(url.replace("https://", "http://"), follow_redirects=False)
    check("http moves to https", plain.status_code in (301, 308), plain.status_code)
    wrong = await http.post("/mcp", json={}, headers={"Authorization": "Bearer wrong"})
    check("wrong token is refused", wrong.status_code == 401, wrong.status_code)
    return (await http.post("/api/eval/token", json=PROFILE)).json()["token"]


async def check_mcp(url: str, http: httpx2.AsyncClient, mode: str) -> None:
    async with Client(streamable_http_client(f"{url}/mcp", http_client=http), mode=mode) as mcp:
        tools = {tool.name for tool in (await mcp.list_tools()).tools}
        check(f"MCP tools ({mode})", tools >= TOOLS, len(tools))
        found = await mcp.call_tool("search_restaurants", {"query": "dosa"})
        check(f"MCP search ({mode})", not found.is_error)
        await mcp.call_tool("add_to_cart", {"dish_id": DOSA, "quantity": 1})
        guess = await mcp.call_tool("place_order", {"confirmation_id": "cnf_guess"})
        check(f"order without preview is refused ({mode})", guess.is_error)
        preview = (await mcp.call_tool("preview_order", {})).structured_content
        order = await mcp.call_tool("place_order", {"confirmation_id": preview["confirmation_id"]})
        check(f"MCP order ({mode})", not order.is_error)


async def check_group(url: str, http: httpx2.AsyncClient, verify: bool) -> None:
    await http.post("/api/cart/items", json={"dish_id": DOSA})
    async with Client(streamable_http_client(f"{url}/mcp", http_client=http)) as mcp:
        link = (await mcp.call_tool("start_group_order", {})).structured_content["link"]
    check("group link points to this site", link.startswith(f"{url}/#group="))
    async with httpx2.AsyncClient(base_url=url, verify=verify) as friend:
        path = f"/api/groups/{link.split('=')[1]}"
        ravi = {"name": "Ravi", "diet": "nonveg", "allergens": []}
        joined = await friend.post(f"{path}/join", json=ravi)
        check("a friend joins without an account", joined.is_success, joined.status_code)


async def check_chat(http: httpx2.AsyncClient) -> None:
    started, first, events = time.perf_counter(), None, []
    async with http.stream("POST", "/api/chat", json={"message": "Find me a masala dosa"}) as reply:
        async for line in reply.aiter_lines():
            if line.startswith("data: "):
                first = first or time.perf_counter() - started
                events.append(json.loads(line[6:]))
    total = time.perf_counter() - started
    check("Genie answers", events[-1]["type"] == "done", events[-1].get("providers"))
    # If a proxy collects the whole answer first, both times are the same.
    check("answer is streamed", first < total * 0.8, f"first {first:.1f} s, all {total:.1f} s")


async def main(url: str, verify: bool) -> None:
    async with httpx2.AsyncClient(base_url=url, timeout=60, verify=verify) as http:
        token = await check_site(url, http)
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx2.AsyncClient(base_url=url, timeout=60, verify=verify, headers=headers) as http:
        for mode in ("auto", "legacy"):
            await check_mcp(url, http, mode)
        await check_group(url, http, verify)
        await check_chat(http)
    sys.exit(failed)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1].rstrip("/"), verify="--local" not in sys.argv))
