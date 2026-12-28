"""Initial Phase 1 PostgreSQL schema with race-safe GiST exclusion constraint.

Revision ID: 0001_phase1_schema
Revises:
Create Date: 2026-12-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0001_phase1_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist;")

    op.create_table(
        "technicians",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("specialty", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "bookings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("booking_ref", sa.String(length=40), nullable=False),
        sa.Column("technician_id", sa.Integer(), nullable=False),
        sa.Column("customer_name", sa.String(length=120), nullable=False),
        sa.Column("customer_phone", sa.String(length=32), nullable=False),
        sa.Column("service_type", sa.String(length=120), nullable=False),
        sa.Column("start_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'confirmed'"), nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("end_time > start_time", name="ck_bookings_valid_time_range"),
        sa.CheckConstraint(
            "status IN ('confirmed', 'pending', 'cancelled')",
            name="ck_bookings_valid_status",
        ),
        postgresql.ExcludeConstraint(
            ("technician_id", "="),
            (sa.text("tstzrange(start_time, end_time, '[)')"), "&&"),
            name="excl_bookings_active_technician_time",
            where=sa.text("status IN ('confirmed', 'pending')"),
            using="gist",
        ),
        sa.ForeignKeyConstraint(["technician_id"], ["technicians.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("booking_ref"),
    )
    op.create_index("ix_bookings_technician_id", "bookings", ["technician_id"], unique=False)
    op.create_index("ix_bookings_call_id", "bookings", ["call_id"], unique=False)

    op.create_table(
        "waiting_list_customers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_name", sa.String(length=120), nullable=False),
        sa.Column("customer_phone", sa.String(length=32), nullable=False),
        sa.Column("preferred_service", sa.String(length=120), nullable=False),
        sa.Column("preferred_technician_id", sa.Integer(), nullable=True),
        sa.Column("preferred_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("preferred_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("priority", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("status", sa.String(length=24), server_default=sa.text("'waiting'"), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("priority BETWEEN 1 AND 5", name="ck_waiting_list_priority_range"),
        sa.CheckConstraint(
            "status IN ('waiting', 'notified', 'booked', 'cancelled')",
            name="ck_waiting_list_valid_status",
        ),
        sa.CheckConstraint(
            "preferred_window_end IS NULL OR preferred_window_start IS NULL "
            "OR preferred_window_end > preferred_window_start",
            name="ck_waiting_list_valid_window",
        ),
        sa.ForeignKeyConstraint(
            ["preferred_technician_id"],
            ["technicians.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("customer_phone"),
    )


def downgrade() -> None:
    op.drop_table("waiting_list_customers")
    op.drop_index("ix_bookings_call_id", table_name="bookings")
    op.drop_index("ix_bookings_technician_id", table_name="bookings")
    op.drop_table("bookings")
    op.drop_table("technicians")

