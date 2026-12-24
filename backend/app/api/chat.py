"""Chat with Genie. The answer is streamed as server-sent events."""

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Callable
from typing import Annotated

from fastapi import APIRouter, Depends, Header
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.agent import genie
from app.api.deps import CurrentUser, DbSession
from app.db import SessionLocal
from app.errors import Conflict
from app.limits import Limit
from app.models import Conversation, User
from app.schemas import CartOut, ChatIn, ChatOut
from app.services import cart, habits, users

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["chat"])

# Users whose message is being answered now. Works because we run a single server process.
_busy: set[uuid.UUID] = set()
_tasks: set[asyncio.Task] = set()


def _start(user: User, authorization: str | None) -> tuple[genie.State, CartOut, str | None, str]:
    with SessionLocal.begin() as session:
        saved = session.get(Conversation, user.id)
        state = genie.State(list(saved.messages), saved.preview) if saved else genie.State()
        # A program already has an MCP token. A person gets one for this message only.
        token = (
            authorization.split()[1] if authorization else users.issue_token(session, user, "mcp")
        )
        return state, cart.view(session, user), habits.describe(session, user), token


def _finish(user: User, state: genie.State, token: str, was_issued: bool) -> None:
    with SessionLocal.begin() as session:
        session.merge(Conversation(user_id=user.id, messages=state.messages, preview=state.preview))
        if was_issued:
            users.revoke_token(session, token)


async def _answer(
    user: User, message: str, authorization: str | None, emit: Callable[[dict | None], None]
) -> None:
    """Runs as its own task, so closing the page cannot stop an order halfway."""
    try:
        state, cart_now, usual, token = await run_in_threadpool(_start, user, authorization)
        try:
            await genie.answer(user, cart_now, usual, state, message, token, emit)
        finally:
            await run_in_threadpool(_finish, user, state, token, authorization is None)
    except Exception:
        logger.exception("Genie failed")
        emit({"type": "error", "message": "Something went wrong. Please try again."})
    finally:
        _busy.discard(user.id)
        emit(None)


def _refuse_if_busy(user: User) -> None:
    if user.id in _busy:
        raise Conflict("still_answering", "Genie is still answering your last message.")


@router.post("", dependencies=[Depends(Limit("chat", 1000))])
async def send(
    body: ChatIn, user: CurrentUser, authorization: Annotated[str | None, Header()] = None
) -> StreamingResponse:
    _refuse_if_busy(user)
    _busy.add(user.id)
    events: asyncio.Queue[dict | None] = asyncio.Queue()
    task = asyncio.create_task(_answer(user, body.message, authorization, events.put_nowait))
    _tasks.add(task)  # asyncio forgets tasks that nobody holds on to
    task.add_done_callback(_tasks.discard)

    async def stream() -> AsyncIterator[str]:
        while (event := await events.get()) is not None:
            yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("")
def history(session: DbSession, user: CurrentUser) -> ChatOut:
    saved = session.get(Conversation, user.id)
    if saved is None:
        return ChatOut(turns=[], awaiting_yes=False)
    return ChatOut(turns=genie.replay(saved.messages), awaiting_yes=saved.preview is not None)


@router.delete("", status_code=204)
def start_again(session: DbSession, user: CurrentUser) -> None:
    _refuse_if_busy(user)
    if saved := session.get(Conversation, user.id):
        session.delete(saved)
