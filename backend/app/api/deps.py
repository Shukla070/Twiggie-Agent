"""Who is making this request?"""

from typing import Annotated

from fastapi import Cookie, Depends, Header
from sqlalchemy.orm import Session

from app.db import get_session
from app.errors import Unauthorized
from app.models import User
from app.services import users

SESSION_COOKIE = "twiggy_session"

# scope="function" commits before the reply is sent. The default commits after it, so a client
# could be told "order placed" and then the save could fail.
#
# A request keeps its connection while it waits for a free thread, and a thread can wait for a free
# connection. With too many requests at once, everybody would wait for each other. So only 10 may
# hold one of the 15 connections. The others wait here, without a thread or a connection.
DbSession = Annotated[Session, Depends(get_session, scope="function", max_concurrency=10)]
SessionCookie = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def logged_in_user(session: DbSession, twiggy_session: SessionCookie = None) -> User:
    """A person using the website. Required for changing the profile."""
    user = users.user_for_token(session, twiggy_session, "session") if twiggy_session else None
    if user is None:
        raise Unauthorized("not_logged_in", "Please log in.")
    return user


def current_user(
    session: DbSession,
    twiggy_session: SessionCookie = None,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """A person using the website, or a program with an MCP bearer token."""
    if authorization is None:
        return logged_in_user(session, twiggy_session)
    scheme, _, token = authorization.partition(" ")
    user = None
    if scheme.lower() == "bearer":
        user = users.user_for_token(session, token.strip(), "mcp")
    if user is None:
        raise Unauthorized("bad_token", "The bearer token is missing, wrong or expired.")
    return user


# An agent holds an MCP token, so it can order food but cannot switch off the user's allergies.
LoggedInUser = Annotated[User, Depends(logged_in_user)]
CurrentUser = Annotated[User, Depends(current_user)]
