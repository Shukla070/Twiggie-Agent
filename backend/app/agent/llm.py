"""Talks to the language model. Amazon Bedrock first, Groq if Bedrock fails."""

import json
import logging
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from typing import Any

from openai import AsyncOpenAI, OpenAIError

from app.config import settings

logger = logging.getLogger(__name__)

_spent_usd: Counter[date] = Counter()  # per day, since the server started


class ModelUnavailable(Exception):
    """No provider could answer."""


@dataclass(frozen=True)
class Provider:
    name: str
    model: str
    client: AsyncOpenAI
    # US dollars per million tokens
    input_price: float
    output_price: float


@dataclass
class Usage:
    """What one turn has used so far."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    providers: set[str] = field(default_factory=set)

    def add(self, provider: Provider, tokens: Any) -> None:
        self.calls += 1
        self.providers.add(provider.name)
        if tokens is None:
            return
        self.input_tokens += tokens.prompt_tokens
        self.output_tokens += tokens.completion_tokens
        cost = (
            tokens.prompt_tokens * provider.input_price
            + tokens.completion_tokens * provider.output_price
        ) / 1_000_000
        self.cost_usd += cost
        _spent_usd[date.today()] += cost


@cache
def providers() -> list[Provider]:
    found = []
    if settings.bedrock_api_key:
        url = f"https://bedrock-mantle.{settings.bedrock_region}.api.aws/v1"
        client = AsyncOpenAI(
            api_key=settings.bedrock_api_key, base_url=url, timeout=30, max_retries=1
        )
        # Price for Mumbai (ap-south-1), from the AWS price list of 22 Dec 2026.
        found.append(Provider("bedrock", "openai.gpt-oss-120b", client, 0.18, 0.71))
    if settings.groq_api_key:
        url = "https://api.groq.com/openai/v1"
        client = AsyncOpenAI(api_key=settings.groq_api_key, base_url=url, timeout=30, max_retries=1)
        found.append(Provider("groq", "openai/gpt-oss-120b", client, 0, 0))  # free plan
    return found


async def ask(
    messages: list[dict],
    tools: list[dict],
    usage: Usage,
    on_text: Callable[[str], None],
    must_answer: bool = False,
) -> dict:
    """Get the next assistant message. Its text is passed to `on_text` while it is written."""
    for provider in providers():
        is_free = provider.input_price == 0
        if not is_free and _spent_usd[date.today()] >= settings.daily_llm_budget_usd:
            continue
        started = False
        try:
            stream = await provider.client.chat.completions.create(
                model=provider.model,
                messages=messages,
                tools=tools,
                tool_choice="none" if must_answer else "auto",
                temperature=0.2,
                max_tokens=2000,
                reasoning_effort=settings.reasoning_effort,
                stream=True,
                stream_options={"include_usage": True},
            )
            text, calls, tokens = "", {}, None
            async for chunk in stream:
                tokens = chunk.usage or tokens
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    started = True
                    text += delta.content
                    on_text(delta.content)
                for part in delta.tool_calls or []:
                    _collect(calls, part)
            usage.add(provider, tokens)
            return assistant_message(text, list(calls.values()))
        except OpenAIError as error:
            logger.warning("%s failed: %s", provider.name, type(error).__name__)
            if started:  # the user has seen half an answer, so do not start a second one
                break
    raise ModelUnavailable


def _collect(calls: dict[int, dict], part: Any) -> None:
    """A tool call can arrive in pieces. Join the pieces that have the same index."""
    call = calls.setdefault(part.index, {"id": "", "name": "", "arguments": ""})
    call["id"] = part.id or call["id"]
    if part.function:
        call["name"] += part.function.name or ""
        call["arguments"] += part.function.arguments or ""


def assistant_message(text: str, calls: list[dict]) -> dict:
    message: dict = {"role": "assistant", "content": text}
    if calls:
        message["tool_calls"] = [
            {
                "id": call["id"],
                "type": "function",
                "function": {"name": call["name"], "arguments": call["arguments"] or "{}"},
            }
            for call in calls
        ]
    return message


def arguments_of(call: dict) -> dict | None:
    """The arguments of a tool call, or None if the model wrote broken JSON."""
    try:
        arguments = json.loads(call["function"]["arguments"])
    except json.JSONDecodeError:
        return None
    return arguments if isinstance(arguments, dict) else None
