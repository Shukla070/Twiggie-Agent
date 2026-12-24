"""add group orders

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24 18:40:00

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "groups",
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("host_id", sa.Uuid(), nullable=False),
        sa.Column("restaurant_id", sa.Text(), nullable=False),
        sa.Column("order_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["host_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["restaurant_id"], ["restaurants.id"]),
        sa.ForeignKeyConstraint(["order_id"], ["orders.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("code"),
    )
    op.create_index("ix_groups_host_id", "groups", ["host_id"])
    op.create_table(
        "friends",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("group_code", sa.Text(), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("diet", sa.Text(), nullable=False),
        sa.Column("allergens", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.CheckConstraint(
            "diet IN ('nonveg', 'eggetarian', 'veg', 'jain')", name="ck_friends_diet"
        ),
        sa.ForeignKeyConstraint(["group_code"], ["groups.code"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("group_code", "number", name="uq_friends_number"),
    )
    op.add_column("carts", sa.Column("group_code", sa.Text(), nullable=True))
    op.create_foreign_key(
        "carts_group_code_fkey", "carts", "groups", ["group_code"], ["code"], ondelete="SET NULL"
    )

    # The same dish can now be in a cart twice: once for the host and once for a friend.
    op.add_column("cart_items", sa.Column("friend_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "cart_items_friend_id_fkey",
        "cart_items",
        "friends",
        ["friend_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("cart_items_pkey", "cart_items")
    op.add_column("cart_items", sa.Column("id", sa.Integer(), sa.Identity(), nullable=False))
    op.create_primary_key("cart_items_pkey", "cart_items", ["id"])
    op.create_unique_constraint(
        "uq_cart_items_person_dish",
        "cart_items",
        ["user_id", "friend_id", "dish_id"],
        postgresql_nulls_not_distinct=True,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DELETE FROM cart_items WHERE friend_id IS NOT NULL")
    op.drop_constraint("uq_cart_items_person_dish", "cart_items")
    op.drop_constraint("cart_items_pkey", "cart_items")
    op.drop_column("cart_items", "id")
    op.create_primary_key("cart_items_pkey", "cart_items", ["user_id", "dish_id"])
    op.drop_column("cart_items", "friend_id")
    op.drop_column("carts", "group_code")
    op.drop_table("friends")
    op.drop_table("groups")
