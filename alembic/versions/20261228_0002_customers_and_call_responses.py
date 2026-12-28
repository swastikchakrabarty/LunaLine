"""Non-destructive migration adding customers, call_responses, and call_turn_records.

Revision ID: 0002_customers_and_calls
Revises: 0001_phase1_schema
Create Date: 2026-12-28
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "0002_customers_and_calls"
down_revision: Union[str, Sequence[str], None] = "0001_phase1_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "customers",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("customer_ref", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column(
            "preferred_language",
            sa.String(length=16),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column("address_landmark", sa.String(length=255), nullable=True),
        sa.Column(
            "do_not_call",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("opted_out_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("opt_out_reason", sa.String(length=255), nullable=True),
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
        sa.CheckConstraint(
            "preferred_language IN ('en', 'hi', 'hinglish')",
            name="ck_customers_valid_language",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("customer_ref"),
        sa.UniqueConstraint("phone"),
    )

    op.add_column("bookings", sa.Column("customer_id", sa.Integer(), nullable=True))
    op.add_column(
        "waiting_list_customers",
        sa.Column("customer_id", sa.Integer(), nullable=True),
    )

    # Non-destructive backfill for any existing bookings or waiting-list rows
    op.execute(
        """
        INSERT INTO customers (customer_ref, name, phone, preferred_language)
        SELECT DISTINCT ON (src.customer_phone)
            'CUST-' || substring(md5(src.customer_phone) FROM 1 FOR 8),
            src.customer_name,
            src.customer_phone,
            'en'
        FROM (
            SELECT customer_name, customer_phone, id FROM bookings
            UNION ALL
            SELECT customer_name, customer_phone, id FROM waiting_list_customers
        ) AS src
        ORDER BY src.customer_phone, src.id
        ON CONFLICT (phone) DO NOTHING;
        """
    )
    op.execute(
        """
        UPDATE bookings AS b
        SET customer_id = c.id
        FROM customers AS c
        WHERE b.customer_phone = c.phone AND b.customer_id IS NULL;
        """
    )
    op.execute(
        """
        UPDATE waiting_list_customers AS w
        SET customer_id = c.id
        FROM customers AS c
        WHERE w.customer_phone = c.phone AND w.customer_id IS NULL;
        """
    )

    op.alter_column("bookings", "customer_id", existing_type=sa.Integer(), nullable=False)
    op.create_index("ix_bookings_customer_id", "bookings", ["customer_id"], unique=False)
    op.create_foreign_key(
        "fk_bookings_customer_id_customers",
        "bookings",
        "customers",
        ["customer_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.alter_column(
        "waiting_list_customers",
        "customer_id",
        existing_type=sa.Integer(),
        nullable=False,
    )
    op.create_index(
        "ix_waiting_list_customers_customer_id",
        "waiting_list_customers",
        ["customer_id"],
        unique=False,
    )
    op.create_foreign_key(
        "fk_waiting_list_customers_customer_id_customers",
        "waiting_list_customers",
        "customers",
        ["customer_id"],
        ["id"],
        ondelete="RESTRICT",
    )

    op.create_table(
        "call_responses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=False),
        sa.Column("run_id", sa.String(length=64), nullable=False),
        sa.Column("call_attempt_id", sa.String(length=64), nullable=False),
        sa.Column("booking_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column(
            "provider",
            sa.String(length=32),
            server_default=sa.text("'mock'"),
            nullable=False,
        ),
        sa.Column(
            "language",
            sa.String(length=16),
            server_default=sa.text("'en'"),
            nullable=False,
        ),
        sa.Column("current_stage", sa.String(length=32), nullable=False),
        sa.Column("outcome", sa.String(length=40), nullable=False),
        sa.Column("dtmf_key", sa.String(length=8), nullable=True),
        sa.Column("retry_count", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column(
            "intent",
            sa.String(length=32),
            server_default=sa.text("'unknown'"),
            nullable=False,
        ),
        sa.Column("appliance_issue", sa.Text(), nullable=True),
        sa.Column("address_landmark", sa.String(length=255), nullable=True),
        sa.Column("preferred_slot_text", sa.Text(), nullable=True),
        sa.Column("preferred_window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("preferred_window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "is_time_uncertain",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "urgency",
            sa.String(length=16),
            server_default=sa.text("'normal'"),
            nullable=False,
        ),
        sa.Column(
            "missing_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "uncertain_fields",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("faq_question", sa.Text(), nullable=True),
        sa.Column(
            "requires_human_handoff",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("handoff_reason", sa.String(length=255), nullable=True),
        sa.Column(
            "opt_out_recorded",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "mongo_sync_status",
            sa.String(length=24),
            server_default=sa.text("'pending'"),
            nullable=False,
        ),
        sa.Column("mongo_sync_error", sa.Text(), nullable=True),
        sa.Column("last_turn_index", sa.Integer(), server_default=sa.text("0"), nullable=False),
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
        sa.CheckConstraint(
            "language IN ('en', 'hi', 'hinglish', 'unknown')",
            name="ck_call_responses_valid_language",
        ),
        sa.CheckConstraint("retry_count >= 0", name="ck_call_responses_nonneg_retries"),
        sa.CheckConstraint(
            "urgency IN ('normal', 'urgent', 'emergency')",
            name="ck_call_responses_valid_urgency",
        ),
        sa.CheckConstraint(
            "mongo_sync_status IN ('pending', 'synced', 'failed')",
            name="ck_call_responses_valid_mongo_status",
        ),
        sa.CheckConstraint(
            "preferred_window_end IS NULL OR preferred_window_start IS NULL "
            "OR preferred_window_end > preferred_window_start",
            name="ck_call_responses_valid_window",
        ),
        sa.ForeignKeyConstraint(["booking_id"], ["bookings.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_call_responses_booking_id", "call_responses", ["booking_id"], unique=False)
    op.create_index("ix_call_responses_call_attempt_id", "call_responses", ["call_attempt_id"], unique=True)
    op.create_index("ix_call_responses_call_id", "call_responses", ["call_id"], unique=True)
    op.create_index("ix_call_responses_customer_id", "call_responses", ["customer_id"], unique=False)
    op.create_index("ix_call_responses_run_id", "call_responses", ["run_id"], unique=False)

    op.create_table(
        "call_turn_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("call_response_id", sa.Integer(), nullable=False),
        sa.Column("call_id", sa.String(length=64), nullable=False),
        sa.Column("turn_index", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=64), nullable=True),
        sa.Column("speaker", sa.String(length=16), nullable=False),
        sa.Column("input_type", sa.String(length=24), nullable=False),
        sa.Column("raw_input", sa.Text(), nullable=False),
        sa.Column("response_text", sa.Text(), nullable=True),
        sa.Column("route", sa.String(length=32), nullable=False),
        sa.Column("extracted_json", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column(
            "mongo_synced",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "speaker IN ('caller', 'assistant', 'system')",
            name="ck_call_turns_speaker",
        ),
        sa.ForeignKeyConstraint(["call_response_id"], ["call_responses.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("call_id", "idempotency_key", name="uq_call_turns_call_id_idempotency_key"),
        sa.UniqueConstraint("call_id", "turn_index", name="uq_call_turns_call_id_turn_index"),
    )
    op.create_index("ix_call_turn_records_call_id", "call_turn_records", ["call_id"], unique=False)
    op.create_index(
        "ix_call_turn_records_call_response_id",
        "call_turn_records",
        ["call_response_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_call_turn_records_call_response_id", table_name="call_turn_records")
    op.drop_index("ix_call_turn_records_call_id", table_name="call_turn_records")
    op.drop_table("call_turn_records")

    op.drop_index("ix_call_responses_run_id", table_name="call_responses")
    op.drop_index("ix_call_responses_customer_id", table_name="call_responses")
    op.drop_index("ix_call_responses_call_id", table_name="call_responses")
    op.drop_index("ix_call_responses_call_attempt_id", table_name="call_responses")
    op.drop_index("ix_call_responses_booking_id", table_name="call_responses")
    op.drop_table("call_responses")

    op.drop_constraint(
        "fk_waiting_list_customers_customer_id_customers",
        "waiting_list_customers",
        type_="foreignkey",
    )
    op.drop_index("ix_waiting_list_customers_customer_id", table_name="waiting_list_customers")
    op.drop_column("waiting_list_customers", "customer_id")

    op.drop_constraint(
        "fk_bookings_customer_id_customers",
        "bookings",
        type_="foreignkey",
    )
    op.drop_index("ix_bookings_customer_id", table_name="bookings")
    op.drop_column("bookings", "customer_id")

    op.drop_table("customers")
