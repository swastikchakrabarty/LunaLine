"""Non-destructive migration adding Phase 3 scheduling_decisions, waitlist_assignments, and human_handoffs.

Revision ID: 0003_phase3_decision_handoff
Revises: 0002_customers_and_calls
Create Date: 2026-12-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase3_decision_handoff"
down_revision: Union[str, Sequence[str], None] = "0002_customers_and_calls"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "scheduling_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("decision_ref", sa.String(length=40), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("call_id", sa.String(length=64), nullable=True),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("waitlist_id", sa.Integer(), nullable=True),
        sa.Column("technician_id", sa.Integer(), nullable=True),
        sa.Column("decision_type", sa.String(length=40), nullable=False),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("previous_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=True),
        sa.Column("previous_start_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("previous_end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_start_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("new_end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "alternative_slots",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["technician_id"], ["technicians.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["waitlist_id"], ["waiting_list_customers.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("decision_ref"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_scheduling_decisions_booking_id", "scheduling_decisions", ["booking_id"], unique=False)
    op.create_index("ix_scheduling_decisions_call_id", "scheduling_decisions", ["call_id"], unique=False)
    op.create_index("ix_scheduling_decisions_run_id", "scheduling_decisions", ["run_id"], unique=False)
    op.create_index("ix_scheduling_decisions_technician_id", "scheduling_decisions", ["technician_id"], unique=False)
    op.create_index("ix_scheduling_decisions_waitlist_id", "scheduling_decisions", ["waitlist_id"], unique=False)

    op.create_table(
        "waitlist_assignments",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("waitlist_id", sa.Integer(), nullable=False),
        sa.Column("released_booking_id", sa.Integer(), nullable=False),
        sa.Column("assigned_booking_id", sa.Integer(), nullable=False),
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column(
            "assigned_status",
            sa.String(length=24),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["assigned_booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["decision_id"], ["scheduling_decisions.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["released_booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["waitlist_id"], ["waiting_list_customers.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assigned_booking_id"),
        sa.UniqueConstraint("released_booking_id"),
        sa.UniqueConstraint("waitlist_id"),
    )

    op.create_table(
        "human_handoffs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("handoff_ref", sa.String(length=40), nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=True),
        sa.Column("run_id", sa.String(length=64), nullable=True),
        sa.Column("booking_id", sa.Integer(), nullable=True),
        sa.Column("customer_id", sa.Integer(), nullable=True),
        sa.Column("reason_code", sa.String(length=64), nullable=False),
        sa.Column("reason_detail", sa.Text(), nullable=False),
        sa.Column(
            "context_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=24),
            server_default=sa.text("'open'"),
            nullable=False,
        ),
        sa.Column("resolution_action", sa.String(length=40), nullable=True),
        sa.Column("resolution_notes", sa.Text(), nullable=True),
        sa.Column("resolved_by", sa.String(length=80), nullable=True),
        sa.Column("resolution_idempotency_key", sa.String(length=64), nullable=True),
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
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'resolved', 'dismissed')",
            name="ck_human_handoffs_valid_status",
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("handoff_ref"),
        sa.UniqueConstraint("resolution_idempotency_key"),
    )
    op.create_index("ix_human_handoffs_booking_id", "human_handoffs", ["booking_id"], unique=False)
    op.create_index("ix_human_handoffs_call_id", "human_handoffs", ["call_id"], unique=False)
    op.create_index("ix_human_handoffs_customer_id", "human_handoffs", ["customer_id"], unique=False)
    op.create_index("ix_human_handoffs_run_id", "human_handoffs", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_human_handoffs_run_id", table_name="human_handoffs")
    op.drop_index("ix_human_handoffs_customer_id", table_name="human_handoffs")
    op.drop_index("ix_human_handoffs_call_id", table_name="human_handoffs")
    op.drop_index("ix_human_handoffs_booking_id", table_name="human_handoffs")
    op.drop_table("human_handoffs")

    op.drop_table("waitlist_assignments")

    op.drop_index("ix_scheduling_decisions_waitlist_id", table_name="scheduling_decisions")
    op.drop_index("ix_scheduling_decisions_technician_id", table_name="scheduling_decisions")
    op.drop_index("ix_scheduling_decisions_run_id", table_name="scheduling_decisions")
    op.drop_index("ix_scheduling_decisions_call_id", table_name="scheduling_decisions")
    op.drop_index("ix_scheduling_decisions_booking_id", table_name="scheduling_decisions")
    op.drop_table("scheduling_decisions")

