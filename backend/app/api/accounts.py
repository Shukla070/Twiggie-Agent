"""Sign up, log in, profile and tokens."""

from fastapi import APIRouter, Depends, Response

from app.api.deps import SESSION_COOKIE, CurrentUser, DbSession, LoggedInUser, SessionCookie
from app.config import settings
from app.limits import Limit
from app.models import User
from app.schemas import EvalProfile, LoginIn, ProfileOut, ProfileUpdate, SignupIn, TokenOut
from app.services import users

router = APIRouter(prefix="/api", tags=["accounts"])


def _start_session(session: DbSession, response: Response, user: User) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        users.issue_token(session, user, "session"),
        max_age=int(settings.session_ttl.total_seconds()),
        httponly=True,  # JavaScript cannot read it, so a script injection cannot steal it
        samesite="lax",  # other websites cannot send it with a POST request
        secure=settings.is_production,  # HTTPS only on the live site
    )


@router.post("/auth/signup", status_code=201, dependencies=[Depends(Limit("signup", 30))])
def sign_up(data: SignupIn, session: DbSession, response: Response) -> ProfileOut:
    user = users.sign_up(session, data)
    _start_session(session, response, user)
    return ProfileOut.model_validate(user)


@router.post("/auth/login", dependencies=[Depends(Limit("login", 20))])
def log_in(data: LoginIn, session: DbSession, response: Response) -> ProfileOut:
    user = users.log_in(session, data)
    _start_session(session, response, user)
    return ProfileOut.model_validate(user)


@router.post("/auth/logout", status_code=204)
def log_out(session: DbSession, response: Response, twiggy_session: SessionCookie = None) -> None:
    if twiggy_session:
        users.revoke_token(session, twiggy_session)
    response.delete_cookie(SESSION_COOKIE)


@router.get("/profile")
def read_profile(user: CurrentUser) -> ProfileOut:
    return ProfileOut.model_validate(user)


@router.patch("/profile")
def update_profile(data: ProfileUpdate, user: LoggedInUser) -> ProfileOut:
    return ProfileOut.model_validate(users.update_profile(user, data))


@router.post("/mcp-token", status_code=201)
def create_mcp_token(session: DbSession, user: LoggedInUser) -> TokenOut:
    """A token to connect this account to an MCP client, such as Cursor."""
    return TokenOut(token=users.issue_token(session, user, "mcp"))


@router.delete("/mcp-token", status_code=204)
def revoke_mcp_tokens(session: DbSession, user: LoggedInUser) -> None:
    users.revoke_mcp_tokens(session, user)


@router.post("/eval/token", dependencies=[Depends(Limit("eval_token", 500))])
def create_eval_token(profile: EvalProfile, session: DbSession) -> TokenOut:
    """For automated tests: create a fresh user with this profile and return their MCP token."""
    user = users.create_eval_user(session, profile)
    return TokenOut(token=users.issue_token(session, user, "mcp"))
