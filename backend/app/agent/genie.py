"""Genie: a loop that lets a language model use our MCP tools to answer one message.

    ask the model -> it wants a tool -> run the tool over MCP -> show the model the result -> repeat

The model has no way to place an order. It can only show a preview. If the person's next message is
a yes, this code places that order.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent.consent import is_yes
from app.agent.llm import ModelUnavailable, Usage, arguments_of, ask, assistant_message
from app.agent.prompt import system_prompt
from app.config import settings
from app.models import User

INDIA = ZoneInfo("Asia/Kolkata")
MAX_STEPS = 10  # model calls per message, so a confused model cannot run forever
TURNS_TO_REMEMBER = 12
TURNS_WITH_FULL_RESULTS = 2
CART_CHANGES = ("add_to_cart", "update_cart_item")

Emit = Callable[[dict], None]


@dataclass
class State:
    """What is remembered between two messages."""

    messages: list[dict] = field(default_factory=list)
    # The preview the user saw in Genie's last message: {"confirmation_id", "second_code"}
    preview: dict | None = None


@dataclass
class Turn:
    """Answers one message."""

    state: State
    text: str
    budget: int
    mcp: Client
    emit: Emit
    usage: Usage = field(default_factory=Usage)
    new_preview: dict | None = None
    cart_changed: bool = False  # since the last preview

    async def run(self, system: str) -> None:
        tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in (await self.mcp.list_tools()).tools
            if tool.name != "place_order"
        ]
        messages = self.state.messages
        messages.append({"role": "user", "content": self.text})

        # A yes only counts for the preview in the last message, and only once.
        preview, self.state.preview = self.state.preview, None
        if preview and is_yes(self.text):
            await self._order_what_was_shown(preview)

        for step in range(1, MAX_STEPS + 1):
            reply = await ask(
                [{"role": "system", "content": system}, *shorten(messages)],
                tools,
                self.usage,
                on_text=lambda text: self.emit({"type": "text", "text": text}),
                must_answer=step == MAX_STEPS,
            )
            calls = reply.get("tool_calls", [])
            # Save a request together with all its results. Half a step would break the next turn.
            results = [await self._run_tool(call) for call in calls]
            messages.extend([reply, *results])
            if not calls:
                if self.cart_changed and "yes" in reply["content"].lower():
                    await self._make_the_preview_real()
                break

        self.state.preview = self.new_preview

    async def _run_tool(self, call: dict) -> dict:
        name, arguments = call["function"]["name"], arguments_of(call)
        event = {"id": call["id"], "name": name, "arguments": arguments or {}}
        self.emit({"type": "tool_start", **event})

        if arguments is None:
            ok, result = False, "The arguments were not valid JSON. Try again."
        elif name == "place_order":
            ok = False
            result = (
                "You cannot place orders. Call preview_order and show it. "
                "When the user replies yes, the app places the order itself."
            )
        else:
            event["arguments"] = arguments = self._without_invented_limits(arguments)
            ok, result = await self._call_mcp(name, arguments)
            if ok and name == "preview_order":
                self.new_preview = {"confirmation_id": result["confirmation_id"]}
                self.cart_changed = False

        self.emit({"type": "tool_end", **event, "ok": ok, "result": result})
        message = self._tool_message(call["id"], result)
        if ok and name in CART_CHANGES:
            self.cart_changed = True
            message["content"] += (
                "\nThe user has not confirmed this. Call preview_order before you answer them."
            )
        return message

    @staticmethod
    def _tool_message(call_id: str, result: dict | str) -> dict:
        content = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        return {"role": "tool", "tool_call_id": call_id, "content": content}

    def _without_invented_limits(self, arguments: dict) -> dict:
        """Models like to turn the usual budget into a hard limit. Only the person can do that."""
        typed = " ".join(m["content"] for m in self.state.messages if m["role"] == "user")
        if str(self.budget) in typed:
            return arguments
        return {
            name: value
            for name, value in arguments.items()
            if name not in ("max_total", "max_price") or value != self.budget
        }

    async def _make_the_preview_real(self) -> None:
        """The model asked for a yes after a cart change, but forgot to call preview_order."""
        call = {"id": f"preview_{len(self.state.messages)}", "name": "preview_order"}
        request = assistant_message("", [{**call, "arguments": "{}"}])
        self.state.messages += [request, await self._run_tool(request["tool_calls"][0])]

    async def _order_what_was_shown(self, preview: dict) -> None:
        """The person said yes to a preview, so place exactly that order.

        It is stored like a tool call of the model, which then only has to tell the user about it.
        """
        event = {"id": f"yes_{len(self.state.messages)}", "name": "place_order", "arguments": {}}
        self.emit({"type": "tool_start", **event})
        ok, result = await self._call_mcp("place_order", preview)
        if ok and not result["placed"]:
            # A large order needs a second yes. We keep the code. The model never sees it.
            self.new_preview = {**preview, "second_code": result.pop("second_code")}
            result["message"] = (
                f"NOT placed yet. Spending above ₹{settings.high_value_limit} needs a second yes. "
                "Tell the user the total again and ask them to confirm this amount."
            )
        self.emit({"type": "tool_end", **event, "ok": ok, "result": result})
        self.state.messages += [
            assistant_message("", [{"id": event["id"], "name": "place_order", "arguments": "{}"}]),
            self._tool_message(event["id"], result),
        ]

    async def _call_mcp(self, name: str, arguments: dict) -> tuple[bool, dict | str]:
        result = await self.mcp.call_tool(name, arguments)
        if result.is_error:
            return False, result.content[0].text
        return True, result.structured_content


def shorten(messages: list[dict]) -> list[dict]:
    """Forget old turns, and the long tool results of all but the latest ones."""
    starts = [i for i, message in enumerate(messages) if message["role"] == "user"]
    first = starts[-TURNS_TO_REMEMBER:][0]
    full_from = starts[-TURNS_WITH_FULL_RESULTS:][0]
    return [
        {**message, "content": "(old result removed, call the tool again if needed)"}
        if message["role"] == "tool" and i < full_from
        else message
        for i, message in enumerate(messages)
        if i >= first
    ]


async def answer(
    user: User, habits: str | None, state: State, text: str, token: str, emit: Emit
) -> None:
    """Answer one message and update `state`. Everything the user sees goes through `emit`."""
    started = datetime.now(INDIA)
    system = system_prompt(user, text, started, habits)
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as http,
        Client(streamable_http_client(settings.mcp_url, http_client=http)) as mcp,
    ):
        turn = Turn(state, text, user.budget, mcp, emit)
        try:
            await turn.run(system)
        except ModelUnavailable:
            apology = "Sorry, I can't think right now. Please try again in a minute."
            state.messages.append({"role": "assistant", "content": apology})
            state.preview = None
            emit({"type": "text", "text": apology})
    usage = turn.usage
    emit(
        {
            "type": "done",
            "awaiting_yes": state.preview is not None,
            "seconds": round((datetime.now(INDIA) - started).total_seconds(), 2),
            "model_calls": usage.calls,
            "input_tokens": usage.input_tokens,
            "output_tokens": usage.output_tokens,
            "cost_usd": round(usage.cost_usd, 6),
            "providers": sorted(usage.providers),
        }
    )
