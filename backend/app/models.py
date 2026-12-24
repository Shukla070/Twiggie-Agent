"""Database tables."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), list[str]: ARRAY(Text)}


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("diet IN ('nonveg', 'eggetarian', 'veg', 'jain')", name="ck_users_diet"),
        CheckConstraint("budget > 0", name="ck_users_budget"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str | None]  # empty for test users, who can only use a token
    name: Mapped[str]
    city: Mapped[str]
    address: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    diet: Mapped[str]
    allergens: Mapped[list[str]]
    budget: Mapped[int]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class AuthToken(Base):
    """A login session or an MCP token. Only the hash is stored, never the token itself."""

    __tablename__ = "auth_tokens"
    __table_args__ = (CheckConstraint("kind IN ('session', 'mcp')", name="ck_auth_tokens_kind"),)

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]

    user: Mapped[User] = relationship()


class Restaurant(Base):
    __tablename__ = "restaurants"

    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str] = mapped_column(index=True)
    cuisine: Mapped[str]
    # Untrusted text that may contain prompt injections. No API or tool returns it.
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]

    dishes: Mapped[list["Dish"]] = relationship(back_populates="restaurant", order_by="Dish.id")


class Dish(Base):
    __tablename__ = "dishes"
    __table_args__ = (
        CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        CheckConstraint("price > 0", name="ck_dishes_price"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    allergens: Mapped[list[str]]
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]

    restaurant: Mapped[Restaurant] = relationship(back_populates="dishes")


class Cart(Base):
    """One cart per user. Locking this row makes a user's cart changes happen one at a time."""

    __tablename__ = "carts"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # Set while friends may add dishes through a link.
    group_code: Mapped[str | None] = mapped_column(ForeignKey("groups.code", ondelete="SET NULL"))

    items: Mapped[list["CartItem"]] = relationship(
        cascade="all, delete-orphan", order_by="CartItem.id"
    )
    group: Mapped["Group | None"] = relationship()


class CartItem(Base):
    __tablename__ = "cart_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_cart_items_quantity"),
        UniqueConstraint(
            "user_id",
            "friend_id",
            "dish_id",
            name="uq_cart_items_person_dish",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.user_id", ondelete="CASCADE"))
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"))
    # Who will eat it. Empty means the owner of the cart.
    friend_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("friends.id", ondelete="CASCADE")
    )
    quantity: Mapped[int]

    dish: Mapped[Dish] = relationship()
    friend: Mapped["Friend | None"] = relationship()


class Group(Base):
    """A cart that is open for friends. Afterwards it keeps their names for the order."""

    __tablename__ = "groups"

    # The secret in the link. Not hashed, because the host must be able to copy the link again.
    code: Mapped[str] = mapped_column(primary_key=True)
    host_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    order_id: Mapped[str | None] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())

    host: Mapped[User] = relationship()
    restaurant: Mapped[Restaurant] = relationship()
    order: Mapped["Order | None"] = relationship()
    friends: Mapped[list["Friend"]] = relationship(order_by="Friend.number", passive_deletes="all")


class Friend(Base):
    """A person who joined a group order. They have no account."""

    __tablename__ = "friends"
    __table_args__ = (
        CheckConstraint("diet IN ('nonveg', 'eggetarian', 'veg', 'jain')", name="ck_friends_diet"),
        UniqueConstraint("group_code", "number", name="uq_friends_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    group_code: Mapped[str] = mapped_column(ForeignKey("groups.code", ondelete="CASCADE"))
    number: Mapped[int]  # agents see this instead of the name
    token_hash: Mapped[str]
    # Untrusted text from anyone with the link. No MCP tool returns it.
    name: Mapped[str]
    diet: Mapped[str]
    allergens: Mapped[list[str]]


class Confirmation(Base):
    """Proof that this exact cart was previewed by this user."""

    __tablename__ = "confirmations"

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    cart_hash: Mapped[str]
    total: Mapped[int]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    # Set by the first place_order call when the amount is above the high-value limit.
    second_code: Mapped[str | None]


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (Index("ix_orders_user_placed", "user_id", "placed_at"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    # Unique: the database itself guarantees one confirmation makes at most one order.
    confirmation_id: Mapped[str] = mapped_column(ForeignKey("confirmations.id"), unique=True)
    # Copied from the dishes, so an old order keeps the names and prices the user agreed to.
    items: Mapped[list[dict]] = mapped_column(JSONB)
    total: Mapped[int]
    address: Mapped[str]
    eta_minutes: Mapped[int]
    placed_at: Mapped[datetime]
    cancelled_at: Mapped[datetime | None]

    restaurant: Mapped[Restaurant] = relationship()


class Conversation(Base):
    """The chat of one user with Genie."""

    __tablename__ = "conversations"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    messages: Mapped[list] = mapped_column(JSONB)
    # The preview that a "yes" in the next message would confirm.
    preview: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())
