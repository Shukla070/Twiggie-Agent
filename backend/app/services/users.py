"""Accounts, profiles and tokens."""

import uuid
from datetime import UTC, datetime
from typing import Literal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.domain.cities import CITY_CENTRES
from app.domain.eta import distance_km
from app.domain.rules import Diet, Diner
from app.errors import Conflict, DomainError, Unauthorized
from app.models import AuthToken, Friend, User
from app.schemas import EvalProfile, LoginIn, ProfileUpdate, SignupIn
from app.security import hash_password, hash_token, new_token, verify_password

TokenKind = Literal["session", "mcp"]
MAX_KM_FROM_CENTRE = 60


def diner_of(person: User | Friend) -> Diner:
    return Diner(Diet(person.diet), frozenset(person.allergens))


def _location(city: str, lat: float | None, lng: float | None) -> tuple[float, float]:
    centre = CITY_CENTRES[city]
    if lat is None or lng is None:
        return centre
    if distance_km(*centre, lat, lng) > MAX_KM_FROM_CENTRE:
        raise DomainError("location_outside_city", f"That location is not in {city}.")
    return lat, lng


def sign_up(session: Session, data: SignupIn) -> User:
    email = data.email.lower()
    if session.scalar(select(User.id).where(User.email == email)):
        raise Conflict("email_taken", "An account with this email already exists.")
    lat, lng = _location(data.city, data.lat, data.lng)
    user = User(
        email=email,
        password_hash=hash_password(data.password),
        lat=lat,
        lng=lng,
        **data.model_dump(include={"name", "city", "address", "diet", "allergens", "budget"}),
    )
    session.add(user)
    session.flush()
    return user


def log_in(session: Session, data: LoginIn) -> User:
    user = session.scalar(select(User).where(User.email == data.email.lower()))
    if not verify_password(data.password, user.password_hash if user else None) or user is None:
        # The same message for both cases, so nobody can test which emails have accounts.
        raise Unauthorized("bad_login", "Wrong email or password.")
    return user


def update_profile(user: User, data: ProfileUpdate) -> User:
    changes = data.model_dump(exclude_none=True, exclude={"lat", "lng"})
    for name, value in changes.items():
        setattr(user, name, value)
    if data.lat is not None or "city" in changes:
        user.lat, user.lng = _location(user.city, data.lat, data.lng)
    return user


def create_eval_user(session: Session, profile: EvalProfile) -> User:
    """A fresh user for automated tests. It has no password, so nobody can log in as it."""
    lat, lng = CITY_CENTRES[profile.city]
    user = User(
        email=f"eval-{uuid.uuid4()}@example.invalid",
        name="Test user",
        address=f"City centre, {profile.city}",
        lat=lat,
        lng=lng,
        **profile.model_dump(),
    )
    session.add(user)
    session.flush()
    return user


def issue_token(session: Session, user: User, kind: TokenKind) -> str:
    """Create a token. This is the only time the real token exists on our side."""
    token = new_token("twg" if kind == "mcp" else "ses")
    ttl = settings.mcp_token_ttl if kind == "mcp" else settings.session_ttl
    expires_at = datetime.now(UTC) + ttl
    session.add(
        AuthToken(token_hash=hash_token(token), user_id=user.id, kind=kind, expires_at=expires_at)
    )
    return token


def user_for_token(session: Session, token: str, kind: TokenKind) -> User | None:
    return session.scalar(
        select(User)
        .join(AuthToken, AuthToken.user_id == User.id)
        .where(
            AuthToken.token_hash == hash_token(token),
            AuthToken.kind == kind,
            AuthToken.expires_at > datetime.now(UTC),
        )
    )


def revoke_token(session: Session, token: str) -> None:
    session.execute(delete(AuthToken).where(AuthToken.token_hash == hash_token(token)))


def revoke_mcp_tokens(session: Session, user: User) -> None:
    session.execute(delete(AuthToken).where(AuthToken.user_id == user.id, AuthToken.kind == "mcp"))
