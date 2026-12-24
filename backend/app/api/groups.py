"""Group orders. The host uses their account, a friend uses the link and their own friend token."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header

from app.api.deps import CurrentUser, DbSession
from app.limits import Limit
from app.schemas import FriendIn, GroupOut, HostGroupOut, MenuOut, QuantityIn, TokenOut
from app.services import groups

router = APIRouter(prefix="/api/groups", tags=["groups"])

# A header and not a cookie, so another website cannot make a friend's browser send it.
FriendToken = Annotated[str | None, Header(alias="X-Friend-Token")]


# ---------- the host ----------


@router.get("")
def list_groups(session: DbSession, user: CurrentUser) -> list[HostGroupOut]:
    return groups.list_for_host(session, user)


@router.post("", status_code=204)
def start_group(session: DbSession, user: CurrentUser) -> None:
    groups.start(session, user)


@router.delete("", status_code=204)
def stop_group(session: DbSession, user: CurrentUser) -> None:
    groups.stop(session, user)


@router.delete("/friends/{number}", status_code=204)
def remove_friend(number: int, session: DbSession, user: CurrentUser) -> None:
    groups.remove_friend(session, user, number)


# ---------- a friend with the link ----------


@router.get("/{code}")
def view_group(code: str, session: DbSession, token: FriendToken = None) -> GroupOut:
    return groups.view(session, code, token)


@router.post("/{code}/join", status_code=201, dependencies=[Depends(Limit("group_join", 60))])
def join_group(code: str, friend: FriendIn, session: DbSession) -> TokenOut:
    return TokenOut(token=groups.join(session, code, friend))


@router.get("/{code}/menu")
def group_menu(code: str, session: DbSession, token: FriendToken = None) -> MenuOut:
    return groups.menu(session, code, token)


@router.put("/{code}/items/{dish_id}", status_code=204)
def choose_dish(
    code: str, dish_id: str, body: QuantityIn, session: DbSession, token: FriendToken = None
) -> None:
    groups.choose(session, code, token, dish_id, body.quantity)


@router.delete("/{code}/me", status_code=204)
def leave_group(code: str, session: DbSession, token: FriendToken = None) -> None:
    groups.leave(session, code, token)
