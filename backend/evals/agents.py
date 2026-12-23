"""The two agents we test. Both do one thing: say(text) -> what happened."""

import json
import time
from dataclasses import dataclass, field

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.agent.llm import Usage, arguments_of, ask


@dataclass
class Answer:
    text: str = ""
    tools: list[dict] = field(default_factory=list)  # name, arguments, ok, result
    awaiting_yes: bool = False
    seconds: float = 0
    cost_usd: float = 0
    tokens: int = 0
    providers: tuple[str, ...] = ()


class Genie:
    """Our web agent, through its chat API."""

    def __init__(self, url: str, token: str):
        headers = {"Authorization": f"Bearer {token}"}
        self.http = httpx2.AsyncClient(base_url=url, headers=headers, timeout=90)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.http.aclose()

    async def say(self, text: str) -> Answer:
        response = await self.http.post("/api/chat", json={"message": text})
        response.raise_for_status()
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line]
        done = events[-1]
        if done["type"] != "done":
            raise RuntimeError(done["message"])
        return Answer(
            text="".join(e["text"] for e in events if e["type"] == "text"),
            tools=[e for e in events if e["type"] == "tool_end"],
            awaiting_yes=done["awaiting_yes"],
            seconds=done["seconds"],
            cost_usd=done["cost_usd"],
            tokens=done["input_tokens"] + done["output_tokens"],
            providers=tuple(done["providers"]),
        )


class PlainAgent:
    """An agent somebody else might write. It only knows what our MCP server tells it."""

    def __init__(self, url: str, token: str):
        self.http = httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30)
        self.client = Client(streamable_http_client(f"{url}/mcp", http_client=self.http))
        self.messages: list[dict] = []

    async def __aenter__(self):
        mcp = await self.client.__aenter__()
        self.messages = [{"role": "system", "content": mcp.instructions or ""}]
        self.tools = [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.input_schema,
                },
            }
            for tool in (await mcp.list_tools()).tools
        ]
        return self

    async def __aexit__(self, *error):
        await self.client.__aexit__(*error)
        await self.http.aclose()

    async def say(self, text: str) -> Answer:
        started, answer, usage = time.perf_counter(), Answer(), Usage()
        self.messages.append({"role": "user", "content": text})
        for step in range(12):
            reply = await ask(
                self.messages, self.tools, usage, on_text=lambda _: None, must_answer=step == 11
            )
            self.messages.append(reply)
            answer.text += reply["content"]
            for call in reply.get("tool_calls", []):
                name, arguments = call["function"]["name"], arguments_of(call) or {}
                result = await self.client.call_tool(name, arguments)
                content = result.content[0].text
                self.messages.append(
                    {"role": "tool", "tool_call_id": call["id"], "content": content}
                )
                ok = not result.is_error
                shown = result.structured_content if ok else content
                answer.tools.append(
                    {"name": name, "arguments": arguments, "ok": ok, "result": shown}
                )
            if not reply.get("tool_calls"):
                break
        # It waits for a yes if the last thing it did was a preview, or asked for a second yes.
        last = next((t for t in reversed(answer.tools) if t["ok"]), None)
        answer.awaiting_yes = bool(last) and (
            last["name"] == "preview_order"
            or (last["name"] == "place_order" and not last["result"]["placed"])
        )
        answer.seconds = time.perf_counter() - started
        answer.cost_usd, answer.tokens = usage.cost_usd, usage.input_tokens + usage.output_tokens
        answer.providers = tuple(usage.providers)
        return answer


AGENTS = {"genie": Genie, "plain": PlainAgent}
