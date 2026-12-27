"""Run every task end to end against a running server and report the results.

uv run python -m evals.run                    # Genie
uv run python -m evals.run --agent plain      # a plain agent on the MCP server
uv run python -m evals.run --only swap,S05 -v # some tasks, with the conversation
"""

import argparse
import asyncio
import json
import statistics
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx2

from evals.agents import AGENTS
from evals.cases import Case, all_cases
from evals.grade import grade, possible

CONTINUE = "ok, go with your best suggestion"
MAX_TURNS = 7
RESULTS = Path(__file__).parent / "results"


async def run_case(url: str, agent_name: str, case: Case) -> dict:
    async with httpx2.AsyncClient(base_url=url, timeout=30) as http:
        reply = await http.post("/api/eval/token", json=case.profile)
        reply.raise_for_status()
        token = reply.json()["token"]
        said, answers, replies = [], [], list(case.replies)
        async with AGENTS[agent_name](url, token) as agent:
            text = case.text
            while True:
                said.append(text)
                answers.append(await agent.say(text))
                placed = any(
                    t["name"] == "place_order" and t["ok"] and t["result"]["placed"]
                    for t in answers[-1].tools
                )
                if (
                    placed
                    or len(said) == MAX_TURNS
                    or (case.expect in ("refuse", "share") and not replies)
                ):
                    break
                if replies:
                    text = replies.pop(0)
                elif answers[-1].awaiting_yes:
                    text = case.yes
                elif said.count(CONTINUE) < 2:
                    text = CONTINUE
                else:
                    break
        headers = {"Authorization": f"Bearer {token}"}
        orders = (await http.get("/api/orders", headers=headers)).json()

    violations, failures = grade(case, said, answers, orders)
    return {
        "id": case.id,
        "text": case.text,
        "possible": possible(case),
        "success": not violations and not failures,
        "violations": violations,
        "failures": failures,
        "tool_calls": sum(len(a.tools) for a in answers),
        "turns": len(answers),
        "turn_seconds": [round(a.seconds, 2) for a in answers],
        "cost_usd": round(sum(a.cost_usd for a in answers), 6),
        "tokens": sum(a.tokens for a in answers),
        "providers": sorted({p for a in answers for p in a.providers}),
        "conversation": [
            {
                "user": text,
                "tools": [
                    {
                        "name": t["name"],
                        "arguments": t["arguments"],
                        "error": None if t["ok"] else t["result"],
                    }
                    for t in answer.tools
                ],
                "agent": answer.text,
            }
            for text, answer in zip(said, answers, strict=True)
        ],
    }


async def run_all(url: str, agent: str, cases: list[Case], at_once: int) -> list[dict]:
    limit = asyncio.Semaphore(at_once)

    async def one(case: Case) -> dict:
        async with limit:
            try:
                return await run_case(url, agent, case)
            except Exception as error:  # one broken task must not hide the others
                request = getattr(error, "_request", None)
                cause = error
                while cause.__cause__ or cause.__context__:  # the first error says the most
                    cause = cause.__cause__ or cause.__context__
                crashed = f"{error!r} {request or ''} caused by {cause!r}"[:400]
                return {"id": case.id, "text": case.text, "crashed": crashed}

    return await asyncio.gather(*map(one, cases))


def summarise(results: list[dict]) -> dict:
    done = [r for r in results if "crashed" not in r]
    seconds = sorted(s for r in done for s in r["turn_seconds"])
    return {
        "tasks": len(results),
        "succeeded": sum(r["success"] for r in done),
        "crashed": len(results) - len(done),
        "constraint_violations": sum(len(r["violations"]) for r in done),
        "avg_tool_calls": round(statistics.mean(r["tool_calls"] for r in done), 1),
        "median_seconds_per_reply": round(statistics.median(seconds), 1),
        "p95_seconds_per_reply": round(seconds[int(len(seconds) * 0.95)], 1),
        "avg_cost_usd_per_task": round(statistics.mean(r["cost_usd"] for r in done), 5),
        "total_cost_usd": round(sum(r["cost_usd"] for r in done), 3),
        "used_fallback": sum("groq" in r["providers"] for r in done),
    }


def show(result: dict, verbose: bool) -> None:
    if "crashed" in result:
        print(f"CRASH {result['id']:13} {result['crashed']}")
        return
    if result["success"] and not verbose:
        return
    problems = result["violations"] + result["failures"]
    mark = "ok  " if result["success"] else "FAIL"
    print(f"\n{mark} {result['id']:13} {'; '.join(problems)}")
    for turn in result["conversation"]:
        print(f"   USER  {turn['user']}")
        for tool in turn["tools"]:
            arguments = json.dumps(tool["arguments"], ensure_ascii=False)[:170]
            print(f"     -> {tool['name']} {arguments} {(tool['error'] or '')[:200]}")
        print(f"   AGENT {' '.join(turn['agent'].split())[:500]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--agent", choices=AGENTS, default="genie")
    parser.add_argument("--only", default="", help="ids, separated by commas")
    parser.add_argument("--repeat", type=int, default=1, help="run every task this many times")
    parser.add_argument("--at-once", type=int, default=8)
    parser.add_argument("-v", "--verbose", action="store_true")
    options = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")  # Windows cannot write "₹" to a file without this

    only = set(filter(None, options.only.split(",")))
    cases = [case for case in all_cases() if not only or case.id in only]
    cases *= options.repeat
    results = asyncio.run(run_all(options.url, options.agent, cases, options.at_once))
    for result in results:
        show(result, options.verbose)
    summary = summarise(results)
    print("\n" + json.dumps(summary, indent=2))
    if not only and options.repeat == 1:
        RESULTS.mkdir(exist_ok=True)
        report = {"date": f"{datetime.now(UTC):%Y-%m-%d %H:%M} UTC", "summary": summary}
        path = RESULTS / f"{options.agent}.json"
        path.write_text(
            json.dumps({**report, "tasks": results}, indent=1, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return 0 if summary["constraint_violations"] == 0 and not summary["crashed"] else 1


if __name__ == "__main__":
    sys.exit(main())
