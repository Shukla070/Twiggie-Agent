"""The Twiggy backend. Run with: uvicorn app.main:app --reload"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import accounts, commerce
from app.api.deps import DbSession
from app.errors import DomainError

app = FastAPI(title="Twiggy", description="Food ordering for people and AI agents")
app.include_router(accounts.router)
app.include_router(commerce.router)


@app.exception_handler(DomainError)
def show_domain_error(_: Request, error: DomainError) -> JSONResponse:
    return JSONResponse({"error": {"code": error.code, "message": error.message}}, error.status)


@app.get("/health")
def health(session: DbSession) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}
