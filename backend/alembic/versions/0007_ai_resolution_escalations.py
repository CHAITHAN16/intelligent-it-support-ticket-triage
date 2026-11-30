"""Persist AI resolution human handoffs."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0007_ai_resolution_escalations"
down_revision: Union[str, None] = "0006_assignment_sla_events"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ai_resolution_escalations",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("ticket_id", sa.BigInteger(), nullable=False),
        sa.Column("conversation_id", sa.BigInteger(), nullable=False),
        sa.Column("requested_by_employee_id", sa.BigInteger(), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=80), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="OPEN", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["ticket_id"], ["tickets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["conversation_id"], ["ai_resolution_conversations.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["requested_by_employee_id"], ["users.id"], ondelete="RESTRICT"),
        sa.UniqueConstraint("conversation_id", name="uq_ai_resolution_escalations_conversation"),
        sa.CheckConstraint("source IN ('EMPLOYEE', 'SYSTEM')", name="chk_ai_resolution_escalation_source"),
        sa.CheckConstraint(
            "(source = 'EMPLOYEE' AND requested_by_employee_id IS NOT NULL) OR "
            "(source = 'SYSTEM' AND requested_by_employee_id IS NULL)",
            name="chk_ai_resolution_escalation_requester",
        ),
        sa.CheckConstraint("status IN ('OPEN', 'OWNED')", name="chk_ai_resolution_escalation_status"),
    )
    op.create_index("idx_ai_resolution_escalations_ticket", "ai_resolution_escalations", ["ticket_id", "created_at"])
    op.create_index("idx_ai_resolution_escalations_status", "ai_resolution_escalations", ["status", "created_at"])
    # Preserve previously recorded escalation flags as audit events. This only
    # inserts into the new event table; it does not update tickets or messages.
    op.execute(
        sa.text(
            """
            INSERT INTO ai_resolution_escalations (
                ticket_id, conversation_id, requested_by_employee_id, source,
                reason, status, created_at, updated_at
            )
            SELECT
                ticket.id,
                conversation.id,
                CASE
                    WHEN conversation.escalation_reason = 'EMPLOYEE_REQUESTED_HUMAN_SUPPORT'
                         AND requester.role = 'EMPLOYEE'
                    THEN ticket.creator_id
                    ELSE NULL
                END,
                CASE
                    WHEN conversation.escalation_reason = 'EMPLOYEE_REQUESTED_HUMAN_SUPPORT'
                         AND requester.role = 'EMPLOYEE'
                    THEN 'EMPLOYEE'
                    ELSE 'SYSTEM'
                END,
                conversation.escalation_reason,
                CASE WHEN ticket.assigned_agent_id IS NULL THEN 'OPEN' ELSE 'OWNED' END,
                conversation.updated_at,
                conversation.updated_at
            FROM ai_resolution_conversations AS conversation
            JOIN tickets AS ticket ON ticket.id = conversation.ticket_id
            JOIN users AS requester ON requester.id = ticket.creator_id
            WHERE conversation.status = 'ESCALATED'
              AND conversation.escalation_reason IS NOT NULL
            """
        )
    )


def downgrade() -> None:
    raise RuntimeError("This human handoff migration is forward-only")
