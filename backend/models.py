from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import Enum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Enum as SqlEnum,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    JSON,
    Numeric,
    Boolean,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class UserRole(str, Enum):
    EMPLOYEE = "EMPLOYEE"
    SUPPORT_AGENT = "SUPPORT_AGENT"
    # AGENT is the public role name; SUPPORT_AGENT remains the persisted enum value.
    AGENT = "SUPPORT_AGENT"
    ADMIN = "ADMIN"


class TicketStatus(str, Enum):
    NEW = "NEW"
    ASSIGNED = "ASSIGNED"
    IN_PROGRESS = "IN_PROGRESS"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


class TicketPriority(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    URGENT = "URGENT"


class AssignmentSource(str, Enum):
    AI = "AI"
    SYSTEM = "SYSTEM"
    HUMAN = "HUMAN"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(SqlEnum(UserRole, name="user_role"), nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("id", "role", name="uq_users_id_role"),
    )


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (UniqueConstraint("name", name="uq_teams_name"),)


class TeamMember(Base):
    __tablename__ = "team_members"

    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"), primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    member_role: Mapped[UserRole] = mapped_column(
        SqlEnum(UserRole, name="user_role", create_type=False),
        nullable=False,
        default=UserRole.SUPPORT_AGENT,
        server_default="SUPPORT_AGENT",
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        ForeignKeyConstraint(["user_id", "member_role"], ["users.id", "users.role"], ondelete="RESTRICT", name="fk_team_member_user_role"),
        CheckConstraint("member_role = 'SUPPORT_AGENT'", name="chk_team_member_role"),
    )


class Ticket(Base):
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str | None] = mapped_column(String(100))
    subcategory: Mapped[str | None] = mapped_column(String(100))
    priority: Mapped[TicketPriority] = mapped_column(SqlEnum(TicketPriority, name="ticket_priority"), nullable=False, default=TicketPriority.MEDIUM, server_default="MEDIUM")
    status: Mapped[TicketStatus] = mapped_column(SqlEnum(TicketStatus, name="ticket_status"), nullable=False, default=TicketStatus.NEW, server_default="NEW")
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    assigned_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    assigned_agent_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    assigned_team: Mapped[Team | None] = relationship("Team", foreign_keys=[assigned_team_id], lazy="joined")

    ai_predicted_category: Mapped[str | None] = mapped_column(String(100))
    ai_predicted_subcategory: Mapped[str | None] = mapped_column(String(100))
    ai_predicted_priority: Mapped[TicketPriority | None] = mapped_column(SqlEnum(TicketPriority, name="ticket_priority", create_type=False))
    ai_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    ai_classification_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    ai_model_version: Mapped[str | None] = mapped_column(String(100))
    ai_triaged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    routing_reason: Mapped[str | None] = mapped_column(Text)
    solution_status: Mapped[str | None] = mapped_column(String(30))
    suggested_solution: Mapped[str | None] = mapped_column(Text)
    knowledge_article_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_base_articles.id", ondelete="SET NULL"))
    solution_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_response_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(["assigned_team_id", "assigned_agent_id"], ["team_members.team_id", "team_members.user_id"], name="fk_ticket_agent_team_membership"),
        CheckConstraint("assigned_agent_id IS NULL OR assigned_team_id IS NOT NULL", name="chk_ticket_agent_requires_team"),
        CheckConstraint("ai_confidence IS NULL OR ai_confidence BETWEEN 0 AND 1", name="chk_ai_confidence"),
        CheckConstraint("ai_classification_confidence IS NULL OR ai_classification_confidence BETWEEN 0 AND 1", name="chk_ai_classification_confidence"),
        CheckConstraint("ai_triaged_at IS NULL OR ai_triaged_at >= created_at", name="chk_ai_triaged_timestamp"),
        CheckConstraint("resolved_at IS NULL OR resolved_at >= created_at", name="chk_resolved_timestamp"),
        CheckConstraint("closed_at IS NULL OR closed_at >= created_at", name="chk_closed_timestamp"),
        Index("idx_tickets_status_priority", "status", "priority"),
        Index("idx_tickets_category", "category", "subcategory"),
        Index("idx_tickets_creator", "creator_id"),
        Index("idx_tickets_assigned_team", "assigned_team_id"),
        Index("idx_tickets_assigned_agent", "assigned_agent_id"),
        Index("idx_tickets_created_at", "created_at"),
    )

    @property
    def assigned_team_name(self) -> str | None:
        return self.assigned_team.name if self.assigned_team is not None else None


class TicketAssignment(Base):
    __tablename__ = "ticket_assignments"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id", ondelete="RESTRICT"))
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    source: Mapped[AssignmentSource] = mapped_column(SqlEnum(AssignmentSource, name="assignment_source"), nullable=False)
    assigned_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    previous_agent_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    routing_reason: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    model_version: Mapped[str | None] = mapped_column(String(100))
    ai_confidence: Mapped[Decimal | None] = mapped_column(Numeric(5, 4))
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    unassigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        ForeignKeyConstraint(["team_id", "agent_id"], ["team_members.team_id", "team_members.user_id"], name="fk_assignment_agent_team_membership"),
        CheckConstraint("agent_id IS NULL OR team_id IS NOT NULL", name="chk_assignment_agent_requires_team"),
        CheckConstraint("team_id IS NOT NULL OR agent_id IS NOT NULL", name="chk_assignment_target"),
        CheckConstraint("(source = 'HUMAN' AND assigned_by_id IS NOT NULL) OR (source IN ('AI', 'SYSTEM') AND assigned_by_id IS NULL)", name="chk_assignment_source_actor"),
        CheckConstraint("ai_confidence IS NULL OR ai_confidence BETWEEN 0 AND 1", name="chk_assignment_ai_confidence"),
        CheckConstraint("unassigned_at IS NULL OR unassigned_at >= assigned_at", name="chk_assignment_dates"),
        Index("idx_ticket_assignments_ticket", "ticket_id", "assigned_at"),
        Index("idx_ticket_assignments_active", "ticket_id", postgresql_where=(unassigned_at.is_(None))),
        Index("idx_ticket_assignments_agent", "agent_id", "assigned_at"),
        Index("idx_ticket_assignments_team", "team_id", "assigned_at"),
        Index("idx_ticket_assignments_source", "source", "assigned_at"),
    )


class SLATarget(Base):
    __tablename__ = "sla_targets"

    priority: Mapped[TicketPriority] = mapped_column(SqlEnum(TicketPriority, name="ticket_priority", create_type=False), primary_key=True)
    response_minutes: Mapped[int] = mapped_column(nullable=False)
    resolution_minutes: Mapped[int] = mapped_column(nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("response_minutes > 0", name="chk_sla_response_minutes_positive"),
        CheckConstraint("resolution_minutes > 0", name="chk_sla_resolution_minutes_positive"),
        CheckConstraint("resolution_minutes >= response_minutes", name="chk_sla_resolution_after_response"),
    )


class TicketFirstResponse(Base):
    __tablename__ = "ticket_first_responses"

    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), primary_key=True)
    comment_id: Mapped[int] = mapped_column(ForeignKey("comments.id", ondelete="RESTRICT"), unique=True, nullable=False)
    agent_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    __table_args__ = (Index("idx_ticket_first_responses_responded_at", "responded_at"),)


class TicketPredictionEvidence(Base):
    __tablename__ = "ticket_prediction_evidence"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    predicted_category: Mapped[str] = mapped_column(String(100), nullable=False)
    predicted_priority: Mapped[TicketPriority] = mapped_column(
        SqlEnum(TicketPriority, name="ticket_priority", create_type=False), nullable=False
    )
    category_model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    priority_model_version: Mapped[str] = mapped_column(String(100), nullable=False)
    runtime_model_version: Mapped[str] = mapped_column(String(150), nullable=False)
    category_probabilities: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    priority_probabilities: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False)
    classification_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    combined_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    predicted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (
        CheckConstraint("classification_confidence BETWEEN 0 AND 1", name="chk_evidence_classification_confidence"),
        CheckConstraint("combined_confidence BETWEEN 0 AND 1", name="chk_evidence_combined_confidence"),
        UniqueConstraint("id", "ticket_id", name="uq_ticket_prediction_evidence_id_ticket"),
        Index("idx_ticket_prediction_evidence_ticket", "ticket_id", "predicted_at", "id"),
    )


class TicketPredictionReview(Base):
    __tablename__ = "ticket_prediction_reviews"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    prediction_evidence_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    reviewer_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    field_name: Mapped[str] = mapped_column(String(20), nullable=False)
    predicted_value: Mapped[str] = mapped_column(String(100), nullable=False)
    confirmed_value: Mapped[str] = mapped_column(String(100), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)
    reviewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        ForeignKeyConstraint(
            ["prediction_evidence_id", "ticket_id"],
            ["ticket_prediction_evidence.id", "ticket_prediction_evidence.ticket_id"],
            name="fk_prediction_review_evidence_ticket",
            ondelete="CASCADE",
        ),
        CheckConstraint("field_name IN ('category', 'priority')", name="chk_prediction_review_field"),
        CheckConstraint("outcome IN ('ACCEPTED', 'OVERRIDDEN')", name="chk_prediction_review_outcome"),
        CheckConstraint(
            "(outcome = 'ACCEPTED' AND predicted_value = confirmed_value) OR "
            "(outcome = 'OVERRIDDEN' AND predicted_value <> confirmed_value)",
            name="chk_prediction_review_outcome_value",
        ),
        Index("idx_ticket_prediction_reviews_ticket", "ticket_id", "reviewed_at", "id"),
        Index("idx_ticket_prediction_reviews_evidence", "prediction_evidence_id"),
    )


class KnowledgeBaseArticle(Base):
    __tablename__ = "knowledge_base_articles"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(String(100), nullable=False)
    resolution_steps: Mapped[str] = mapped_column(Text, nullable=False)
    keywords: Mapped[str] = mapped_column(Text, nullable=False, default="")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_knowledge_base_articles_active_category", "active", "category"),)


class TicketStatusHistory(Base):
    __tablename__ = "ticket_status_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    old_status: Mapped[TicketStatus | None] = mapped_column(SqlEnum(TicketStatus, name="ticket_status", create_type=False))
    new_status: Mapped[TicketStatus] = mapped_column(SqlEnum(TicketStatus, name="ticket_status", create_type=False), nullable=False)
    changed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("old_status IS NULL OR old_status <> new_status", name="chk_status_changed"),
        Index("idx_ticket_status_history_ticket", "ticket_id", "changed_at"),
    )


class TicketFieldHistory(Base):
    __tablename__ = "ticket_field_history"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    field_name: Mapped[str] = mapped_column(String(100), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text)
    new_value: Mapped[str | None] = mapped_column(Text)
    changed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        CheckConstraint("field_name IN ('category', 'subcategory', 'priority')", name="chk_field_history_field_name"),
        CheckConstraint("old_value IS DISTINCT FROM new_value", name="chk_field_history_changed"),
        Index("idx_ticket_field_history_ticket", "ticket_id", "changed_at"),
    )


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (Index("idx_comments_ticket", "ticket_id", "created_at"),)


class AIResolutionConversation(Base):
    __tablename__ = "ai_resolution_conversations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="ACTIVE", server_default="ACTIVE")
    escalation_reason: Mapped[str | None] = mapped_column(String(80))
    provider_model: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("ticket_id", name="uq_ai_resolution_conversations_ticket"),
        CheckConstraint("status IN ('ACTIVE', 'ESCALATED', 'RESOLVED')", name="chk_ai_resolution_conversation_status"),
        Index("idx_ai_resolution_conversations_status", "status", "updated_at"),
    )


class AIResolutionEscalation(Base):
    __tablename__ = "ai_resolution_escalations"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    ticket_id: Mapped[int] = mapped_column(ForeignKey("tickets.id", ondelete="CASCADE"), nullable=False)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("ai_resolution_conversations.id", ondelete="CASCADE"), nullable=False
    )
    requested_by_employee_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    reason: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="OPEN", server_default="OPEN")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        UniqueConstraint("conversation_id", name="uq_ai_resolution_escalations_conversation"),
        CheckConstraint("source IN ('EMPLOYEE', 'SYSTEM')", name="chk_ai_resolution_escalation_source"),
        CheckConstraint(
            "(source = 'EMPLOYEE' AND requested_by_employee_id IS NOT NULL) OR "
            "(source = 'SYSTEM' AND requested_by_employee_id IS NULL)",
            name="chk_ai_resolution_escalation_requester",
        ),
        CheckConstraint("status IN ('OPEN', 'OWNED')", name="chk_ai_resolution_escalation_status"),
        Index("idx_ai_resolution_escalations_ticket", "ticket_id", "created_at"),
        Index("idx_ai_resolution_escalations_status", "status", "created_at"),
    )


class AIResolutionMessage(Base):
    __tablename__ = "ai_resolution_messages"

    id: Mapped[int] = mapped_column(BigInteger, Identity(always=True), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("ai_resolution_conversations.id", ondelete="CASCADE"), nullable=False
    )
    speaker: Mapped[str] = mapped_column(String(20), nullable=False)
    author_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        CheckConstraint("speaker IN ('EMPLOYEE', 'AI')", name="chk_ai_resolution_message_speaker"),
        CheckConstraint(
            "(speaker = 'AI' AND author_id IS NULL) OR (speaker = 'EMPLOYEE' AND author_id IS NOT NULL)",
            name="chk_ai_resolution_message_author",
        ),
        Index("idx_ai_resolution_messages_conversation", "conversation_id", "created_at", "id"),
    )
