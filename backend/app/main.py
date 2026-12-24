"""The Twiggy backend. Run with: uvicorn app.main:app --reload"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.routing import Route

from app.api import accounts, chat, commerce, groups
from app.api.deps import DbSession
from app.config import settings
from app.errors import DomainError
from app.mcp_server import mcp, mcp_app


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy", description="Food ordering for people and AI agents", lifespan=lifespan
)
app.include_router(accounts.router)
app.include_router(commerce.router)
app.include_router(groups.router)
app.include_router(chat.router)
app.router.routes.append(Route("/mcp", endpoint=mcp_app))


@app.exception_handler(DomainError)
def show_domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse({"error": {"code": error.code, "message": error.message}}, error.status)


@app.get("/health")
def health(session: DbSession) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


# Last, because "/" matches everything. In development Vite serves the page instead.
if settings.web_dir.is_dir():
    app.mount("/", StaticFiles(directory=settings.web_dir, html=True), name="web")
