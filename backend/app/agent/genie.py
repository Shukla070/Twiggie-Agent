"""Genie: a loop that lets a language model use our MCP tools to answer one message.

    ask the model -> it wants a tool -> run the tool over MCP -> show the model the result -> repeat

The model has no way to place an order. It can only show a preview. If the person's next message is
a yes, this code places that order.
"""

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent.consent import has_a_yes, is_yes
from app.agent.llm import ModelUnavailable, Usage, arguments_of, ask, assistant_message
from app.agent.prompt import cannot_eat, system_prompt, wants_group_order
from app.config import settings
from app.models import User
from app.schemas import CartOut
from app.services.catalogue import dish_words

INDIA = ZoneInfo("Asia/Kolkata")
STUCK = "Sorry, I got stuck there. Your cart shows what I have so far. What should I change?"
MAX_STEPS = 10  # model calls per message, so a confused model cannot run forever
TURNS_TO_REMEMBER = 12
TURNS_WITH_FULL_RESULTS = 2
CART_CHANGES = ("add_to_cart", "update_cart_item")
ASKS_FOR_YES = re.compile("yes|haan|हाँ|हां", re.IGNORECASE)
SAYS_IT_IS_ORDERED = re.compile(
    r"order(ed)?( is| has been| was|['’]s)?( now| all| also)? (confirmed|placed|on (its|the) way)"
    r"|order (for|from|of) [^.!?\n]{0,90} (is|has been) (now )?(confirmed|placed)|order is all set"
    r"|(placed|confirmed) (your|the) order|(order|confirm|place)\w* ho (gaya|chuka)"
    r"|ऑर्डर((?!नहीं)[^।!.\n]){0,40}(हो (गया|चुका)|(दिया|रखा) गया)",
    re.IGNORECASE,
)
SAYS_IT_ORDERS_NOW = re.compile(r"I(['’]ll| will)[^.!?\n]* place (your|the|it\b)", re.IGNORECASE)
DISH_NAME = re.compile(r'id": "D\d{4}", "name": "([^"]+)"')  # in the tool results
NOT_WANTED = re.compile(r"\b(no|not|but|without|except|instead of) \w+", re.IGNORECASE)
NOT_A_DISH = {"veg", "egg", "peanut"}  # in dish names, but people also use them for their diet
ORDER_ID = re.compile(r"ORD\W{0,3}(\w*\d\w*)")  # models like to write a longer dash
# Shown to the model right behind the message. In the system prompt it was mostly ignored.
NOT_A_PLAIN_YES = (
    "\n\n(Note from the app: this was not a plain yes, so NOTHING IS ORDERED, and you can't order. "
    "Do or answer what else they said. Then call preview_order and ask them to reply yes.)"
)
NO_PREVIEW = (
    "\n\n(Note from the app: there was no preview before this, so this yes ORDERS NOTHING. If you "
    "had offered a dish, add it unless it is in the cart, call preview_order and ask for a yes to "
    "that. If you had asked something else, go on with that.)"
)
ASKS_FOR_MORE = re.compile(r"\b(else|others?|another|more|besides?|different|aur)\b|और", re.I)
SEARCH_AGAIN = (
    "\n\n(Note from the app: if they want to see more dishes, search again first. Name only dishes "
    "that are in a search or menu result which you can still see.)"
)
CORRECTION = "\n\nSorry, that was wrong: **nothing is ordered yet**. This still needs your yes."
NO_ORDER = (
    "\n\nSorry, that was wrong: **nothing was ordered in this chat**, and your cart is empty."
)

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
    user: User
    cart: CartOut  # before this message
    mcp: Client
    emit: Emit
    usage: Usage = field(default_factory=Usage)
    new_preview: dict | None = None
    cart_changed: bool = False  # since the last preview
    preview_lapsed: bool = False  # there was one, but this message is not a yes to it
    placed: bool = False  # an order, in this turn
    swap_noticed: bool = False
    looked_at_order: bool = False  # a real one, so "it is on its way" is true
    not_found: list[str] = field(default_factory=list)  # dishes and restaurants that do not exist

    async def run(self, system: str) -> None:
        tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": _with_dish_name(tool.input_schema),
                },
            }
            for tool in (await self.mcp.list_tools()).tools
            if tool.name != "place_order"
        ]
        messages = self.state.messages
        position = len(messages)
        messages.append({"role": "user", "content": self.text})

        # A yes only counts for the preview in the last message, and only once.
        preview, self.state.preview = self.state.preview, None
        if preview and is_yes(self.text, " ".join(item.name for item in self.cart.items)):
            await self._order_what_was_shown(preview)
        elif preview:
            self.preview_lapsed = True
        note = ""
        if self.preview_lapsed and has_a_yes(self.text):
            note = NOT_A_PLAIN_YES
        elif preview is None and has_a_yes(self.text):
            note = NO_PREVIEW
        elif ASKS_FOR_MORE.search(self.text):
            note = SEARCH_AGAIN
        asked = {"role": "user", "content": self.text + note}

        for step in range(1, MAX_STEPS + 1):
            reply = await ask(
                [
                    {"role": "system", "content": system},
                    *shorten([*messages[:position], asked, *messages[position + 1 :]]),
                ],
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
                if not reply["content"].strip():  # seen after many failed steps
                    reply["content"] = STUCK
                    self.emit({"type": "text", "text": STUCK})
                if self._claims_a_false_order(reply["content"]):
                    correction = CORRECTION if self._something_waits() else NO_ORDER
                    reply["content"] += correction
                    self.emit({"type": "text", "text": correction})
                    if self._something_waits():
                        await self._make_the_preview_real()
                elif self._shows_a_preview(reply["content"]):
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
        elif name == "add_to_cart" and (named := self._names_another_dish(arguments)):
            self.swap_noticed = True
            ok = False
            result = (
                f"Nothing was added. The user said '{named}', but '{arguments['dish_name']}' is "
                "something else. Search for what they said and add that. Only if they really want "
                "this one, call add_to_cart again."
            )
        else:
            event["arguments"] = arguments = self._without_invented_limits(arguments)
            ok, result = await self._call_mcp(name, arguments)
            if ok and name == "search_restaurants" and not result["exact_match"]:
                self.not_found.append(str(arguments.get("query") or arguments.get("cuisine")))
            if not ok and "[restaurant_not_found]" in result:
                self.not_found.append(str(arguments.get("restaurant_id")))
            if ok and name in ("track_order", "cancel_order"):
                self.looked_at_order = True
            if ok and name == "preview_order":
                # The model does not need it, and once showed it to a user as the order id.
                self.new_preview = {"confirmation_id": result.pop("confirmation_id")}
                self.cart_changed = False
            if ok and name == "start_group_order":
                # The page shows it. A model could copy the long code wrong.
                del result["link"]
                result["message"] = (
                    "The link with a copy button is already below your answer, so do not write it "
                    "or a placeholder. Ask the user to tell you when everyone has chosen."
                )

        self.emit({"type": "tool_end", **event, "ok": ok, "result": result})
        message = self._tool_message(call["id"], result)
        if ok and name in CART_CHANGES:
            self.cart_changed = True
            message["content"] += (
                "\nThe user wants friends to choose too. Call start_group_order now, not a preview."
                if wants_group_order(self.text)
                else "\nIf the user named another dish too, add that one now. The user has not "
                "confirmed this. Call preview_order before you answer them."
            )
        if ok and name == "preview_order":
            message["content"] += self._what_to_explain()
        return message

    def _names_another_dish(self, arguments: dict) -> str:
        """Dish words the person typed, if none of them is in the dish that the model picked.

        Only words from dishes in this chat count. Said once per message, because the person may
        have typed "paratha is too oily", and code can't understand that.
        """
        picked = dish_words(str(arguments.get("dish_name") or ""))
        if self.swap_noticed or not picked:
            return ""
        results = " ".join(m["content"] for m in self.state.messages if m["role"] == "tool")
        known = set().union(*map(dish_words, DISH_NAME.findall(results))) - NOT_A_DISH
        typed = dish_words(NOT_WANTED.sub(" ", self.text)) & known
        return "" if typed & picked else " ".join(sorted(typed))

    def _what_to_explain(self) -> str:
        """Models tend to swap a dish without a word. A note right before they write prevents it."""
        reasons = [f"no exact match was found for '{query}'" for query in self.not_found]
        reasons += cannot_eat(self.user, self.text)
        if not reasons:
            return ""
        return (
            f"\nNote: {' and '.join(reasons)}. If this is something else than they asked for, "
            "start your answer by saying that you can't offer what they asked for, and why."
        )

    @staticmethod
    def _tool_message(call_id: str, result: dict | str) -> dict:
        content = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        return {"role": "tool", "tool_call_id": call_id, "content": content}

    def _without_invented_limits(self, arguments: dict) -> dict:
        """Models like to turn the usual budget into a hard limit. Only the person can do that."""
        typed = " ".join(m["content"] for m in self.state.messages if m["role"] == "user")
        if str(self.user.budget) in typed:
            return arguments
        return {
            name: value
            for name, value in arguments.items()
            if name not in ("max_total", "max_price") or value != self.user.budget
        }

    def _shows_a_preview(self, text: str) -> bool:
        """Does the model ask for a yes to the cart, although preview_order was not called?"""
        if not ASKS_FOR_YES.search(text):
            return False
        about_the_cart = self.preview_lapsed or str(self.cart.total) in text.replace(",", "")
        return self.cart_changed or bool(
            self.cart.items and about_the_cart and self.new_preview is None
        )

    def _something_waits(self) -> bool:
        return bool(self.cart.items or self.cart_changed)

    def _claims_a_false_order(self, text: str) -> bool:
        """Does the model say it is ordered, although it is not?"""
        if self.placed:
            return False
        real = " ".join(m["content"] for m in self.state.messages if m["role"] == "tool")
        if not self._something_waits():
            # It may talk about an order from before. Without any order in this chat, it is false.
            if ORDER_ID.search(real) or ASKS_FOR_YES.search(text):
                return False
            return bool(SAYS_IT_IS_ORDERED.search(text) or ORDER_ID.search(text))
        if any(order_id not in real for order_id in ORDER_ID.findall(text)):
            return True  # an invented order id, whatever the language around it
        asks = ASKS_FOR_YES.search(text)
        if self.looked_at_order or (asks and self._preview_is_real()):
            return False
        return bool(
            SAYS_IT_IS_ORDERED.search(text) or (not asks and SAYS_IT_ORDERS_NOW.search(text))
        )

    def _preview_is_real(self) -> bool:
        return self.new_preview is not None and not self.cart_changed

    async def _make_the_preview_real(self) -> None:
        """The model wrote as if there was a preview, but forgot to call preview_order."""
        if self._preview_is_real():
            return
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
                f"NOT placed yet. {result['reason']} That needs a second yes. "
                "Tell the user exactly this and ask them to confirm."
            )
        self.placed = ok and result["placed"]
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


def _with_dish_name(schema: dict) -> dict:
    """For other agents the name is optional. Ours must always send it, so the id gets checked."""
    if "dish_name" not in schema["properties"]:
        return schema
    return {**schema, "required": [*schema.get("required", []), "dish_name"]}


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


def replay(messages: list[dict]) -> list[dict]:
    """Turn a saved chat back into the events that were streamed when it happened."""
    turns, calls = [], {}
    for message in messages:
        if message["role"] == "user":
            turns.append({"message": message["content"], "events": []})
            continue
        events = turns[-1]["events"]
        if message["role"] == "assistant":
            if message["content"]:
                events.append({"type": "text", "text": message["content"]})
            calls = {call["id"]: call for call in message.get("tool_calls", [])}
        else:
            call = calls[message["tool_call_id"]]
            ok, result = _read_result(message["content"])
            event = {"id": call["id"], "name": call["function"]["name"]}
            event["arguments"] = arguments_of(call) or {}
            events.append({"type": "tool_end", **event, "ok": ok, "result": result})
    return turns


def _read_result(content: str) -> tuple[bool, dict | str]:
    """A result is JSON, sometimes followed by a note for the model. An error is plain text."""
    try:
        return True, json.JSONDecoder().raw_decode(content)[0]
    except json.JSONDecodeError:
        return False, content


async def answer(
    user: User, cart: CartOut, habits: str | None, state: State, text: str, token: str, emit: Emit
) -> None:
    """Answer one message and update `state`. Everything the user sees goes through `emit`."""
    started = datetime.now(INDIA)
    system = system_prompt(user, text, started, cart, habits)
    async with (
        httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as http,
        Client(streamable_http_client(settings.mcp_url, http_client=http)) as mcp,
    ):
        turn = Turn(state, text, user, cart, mcp, emit)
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
