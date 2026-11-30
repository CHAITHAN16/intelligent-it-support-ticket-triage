from __future__ import annotations

import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import get_current_user
from database import get_db
from models import (
    AIResolutionConversation,
    AIResolutionEscalation,
    AIResolutionMessage,
    KnowledgeBaseArticle,
    Ticket,
    TicketStatus,
    TicketStatusHistory,
    User,
    UserRole,
)
from routers.tickets import _require_ticket_access
from schemas.ai_resolution import (
    AIResolutionEscalationResponse,
    AIResolutionConfirmRequest,
    AIResolutionMessageCreate,
    AIResolutionResponse,
)
from services.ai_provider import AIProviderError
from services.ai_resolution_service import AIResolutionService
from services.basic_assistance_service import BasicAssistanceService
from services.resolution_service import ResolutionDecision, evaluate_resolution_eligibility


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/tickets", tags=["ai-resolution"])
_RESOLVABLE_STATUSES = {
    TicketStatus.NEW,
    TicketStatus.ASSIGNED,
    TicketStatus.IN_PROGRESS,
    TicketStatus.WAITING_FOR_USER,
}


def _require_ticket(ticket_id: int, db: Session, current_user: User, *, employee_action: bool) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    _require_ticket_access(ticket, current_user, db)
    if employee_action and (current_user.role != UserRole.EMPLOYEE or ticket.creator_id != current_user.id):
        raise HTTPException(status_code=403, detail="Only the ticket's employee can use AI resolution actions")
    return ticket


def _find_conversation(ticket_id: int, db: Session) -> AIResolutionConversation | None:
    return db.scalar(
        select(AIResolutionConversation).where(AIResolutionConversation.ticket_id == ticket_id)
    )


def _article_and_decision(ticket: Ticket, db: Session):
    article = db.get(KnowledgeBaseArticle, ticket.knowledge_article_id) if ticket.knowledge_article_id else None
    article_is_available = article is not None and article.active
    classification_confidence = (
        float(ticket.ai_classification_confidence)
        if ticket.ai_classification_confidence is not None
        else None
    )
    knowledge_match_confidence = (
        float(ticket.solution_confidence) if ticket.solution_confidence is not None else None
    )
    try:
        decision = evaluate_resolution_eligibility(
            category=ticket.ai_predicted_category or ticket.category,
            title=ticket.title,
            description=ticket.description,
            classification_confidence=classification_confidence,
            knowledge_match_status=ticket.solution_status if article_is_available else "NO_MATCH",
            knowledge_match_confidence=knowledge_match_confidence,
        )
    except ValueError:
        logger.error("Invalid AI resolution configuration: ticket_id=%s", ticket.id)
        decision = ResolutionDecision(
            eligible=False,
            reason="AI_CONFIGURATION_INVALID",
            classification_confidence=classification_confidence,
            knowledge_match_confidence=knowledge_match_confidence,
        )
    return article if article_is_available else None, decision


def _response(
    ticket: Ticket,
    conversation: AIResolutionConversation | None,
    db: Session,
) -> AIResolutionResponse:
    article, decision = _article_and_decision(ticket, db)
    messages = []
    if conversation is not None:
        messages = db.scalars(
            select(AIResolutionMessage)
            .where(AIResolutionMessage.conversation_id == conversation.id)
            .order_by(AIResolutionMessage.created_at.asc(), AIResolutionMessage.id.asc())
        ).all()
    escalation = (
        db.scalar(
            select(AIResolutionEscalation)
            .where(AIResolutionEscalation.conversation_id == conversation.id)
            .order_by(AIResolutionEscalation.created_at.desc(), AIResolutionEscalation.id.desc())
        )
        if conversation is not None
        else None
    )
    assigned_agent = db.get(User, ticket.assigned_agent_id) if ticket.assigned_agent_id is not None else None
    basic_context = (
        BasicAssistanceService.build_context(ticket, article, messages).as_dict()
        if not decision.eligible
        else None
    )
    return AIResolutionResponse(
        mode="GUIDED" if decision.eligible else "BASIC",
        status=conversation.status if conversation is not None else "NOT_STARTED",
        eligible=decision.eligible,
        eligibility_reason=None if decision.eligible else decision.reason,
        escalation_reason=(
            conversation.escalation_reason
            if conversation is not None and conversation.escalation_reason
            else None
        ),
        classification_confidence=decision.classification_confidence,
        knowledge_match_confidence=decision.knowledge_match_confidence,
        assigned_team_name=ticket.assigned_team_name,
        assigned_agent_id=ticket.assigned_agent_id,
        assigned_agent_name=assigned_agent.name if assigned_agent is not None else None,
        escalation_status=escalation.status if escalation is not None else None,
        escalation_source=escalation.source if escalation is not None else None,
        escalation_requested_at=escalation.created_at if escalation is not None else None,
        escalation_requested_by_employee_id=(
            escalation.requested_by_employee_id if escalation is not None else None
        ),
        messages=messages,
        basic_context=basic_context,
    )


def _persist_escalation(
    ticket: Ticket,
    conversation: AIResolutionConversation,
    reason: str,
    db: Session,
    *,
    requested_by_employee_id: int | None = None,
    source: str = "SYSTEM",
) -> AIResolutionResponse:
    conversation = db.scalar(
        select(AIResolutionConversation)
        .where(AIResolutionConversation.id == conversation.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ) or conversation
    existing = db.scalar(
        select(AIResolutionEscalation).where(AIResolutionEscalation.conversation_id == conversation.id)
    )
    if existing is not None:
        return _response(ticket, conversation, db)
    db.add(
        AIResolutionEscalation(
            ticket_id=ticket.id,
            conversation_id=conversation.id,
            requested_by_employee_id=requested_by_employee_id,
            source=source,
            reason=reason,
            status="OWNED" if ticket.assigned_agent_id is not None else "OPEN",
        )
    )
    conversation.status = "ESCALATED"
    conversation.escalation_reason = reason
    conversation.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _response(ticket, conversation, db)


def _require_unresolved_ticket(ticket: Ticket) -> None:
    if ticket.status in {TicketStatus.RESOLVED, TicketStatus.CLOSED}:
        raise HTTPException(status_code=409, detail="This ticket is already resolved. Review its resolution summary instead.")


def _start_basic_assistance(
    ticket: Ticket,
    conversation: AIResolutionConversation,
    article: KnowledgeBaseArticle | None,
    db: Session,
) -> AIResolutionResponse:
    existing_ai_message = db.scalar(
        select(AIResolutionMessage.id).where(
            AIResolutionMessage.conversation_id == conversation.id,
            AIResolutionMessage.speaker == "AI",
        )
    )
    if existing_ai_message is None:
        history = db.scalars(
            select(AIResolutionMessage)
            .where(AIResolutionMessage.conversation_id == conversation.id)
            .order_by(AIResolutionMessage.created_at.asc(), AIResolutionMessage.id.asc())
        ).all()
        db.add(
            AIResolutionMessage(
                conversation_id=conversation.id,
                speaker="AI",
                body=BasicAssistanceService.reply(ticket, article, history),
            )
        )
        conversation.status = "ACTIVE"
        conversation.updated_at = datetime.now(timezone.utc)
        db.commit()
    return _response(ticket, conversation, db)


def _generate_assistant_reply(
    ticket: Ticket,
    conversation: AIResolutionConversation,
    article: KnowledgeBaseArticle,
    db: Session,
) -> AIResolutionResponse:
    history = db.scalars(
        select(AIResolutionMessage)
        .where(AIResolutionMessage.conversation_id == conversation.id)
        .order_by(AIResolutionMessage.created_at.asc(), AIResolutionMessage.id.asc())
    ).all()
    service = AIResolutionService()
    try:
        reply = service.generate_reply(ticket, article, history)
    except AIProviderError as error:
        logger.warning(
            "AI resolution provider unavailable: ticket_id=%s error_type=%s",
            ticket.id,
            type(error).__name__,
        )
        return _persist_escalation(ticket, conversation, "AI_PROVIDER_UNAVAILABLE", db)
    except Exception as error:
        logger.error(
            "Unexpected AI resolution failure: ticket_id=%s error_type=%s",
            ticket.id,
            type(error).__name__,
        )
        return _persist_escalation(ticket, conversation, "AI_PROVIDER_UNAVAILABLE", db)

    if not reply.strip():
        return _persist_escalation(ticket, conversation, "AI_PROVIDER_UNAVAILABLE", db)

    provider = service.provider
    conversation.provider_model = getattr(provider, "model", None)
    conversation.updated_at = datetime.now(timezone.utc)
    db.add(AIResolutionMessage(conversation_id=conversation.id, speaker="AI", body=reply.strip()))
    db.commit()
    return _response(ticket, conversation, db)


@router.get("/{ticket_id}/ai-resolution", response_model=AIResolutionResponse)
def get_ai_resolution(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIResolutionResponse:
    ticket = _require_ticket(ticket_id, db, current_user, employee_action=True)
    return _response(ticket, _find_conversation(ticket_id, db), db)


@router.post(
    "/{ticket_id}/ai-resolution/start",
    response_model=AIResolutionResponse,
    status_code=status.HTTP_200_OK,
)
def start_ai_resolution(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIResolutionResponse:
    ticket = _require_ticket(ticket_id, db, current_user, employee_action=True)
    _require_unresolved_ticket(ticket)
    article, decision = _article_and_decision(ticket, db)
    if decision.eligible and ticket.ai_triaged_at is None:
        raise HTTPException(status_code=409, detail="Ticket triage is still processing")

    conversation = _find_conversation(ticket_id, db)
    if conversation is None:
        conversation = AIResolutionConversation(ticket_id=ticket.id)
        db.add(conversation)
        db.flush()
    if conversation.status != "ACTIVE" and conversation.status in {"ESCALATED", "RESOLVED"}:
        return _response(ticket, conversation, db)
    if not decision.eligible:
        return _start_basic_assistance(ticket, conversation, article, db)
    if db.scalar(
        select(AIResolutionMessage.id).where(
            AIResolutionMessage.conversation_id == conversation.id,
            AIResolutionMessage.speaker == "AI",
        )
    ) is not None:
        return _response(ticket, conversation, db)

    if not decision.eligible or article is None:
        return _persist_escalation(ticket, conversation, decision.reason, db)

    db.commit()
    return _generate_assistant_reply(ticket, conversation, article, db)


@router.post("/{ticket_id}/ai-resolution/messages", response_model=AIResolutionResponse)
def add_ai_resolution_message(
    ticket_id: int,
    payload: AIResolutionMessageCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIResolutionResponse:
    ticket = _require_ticket(ticket_id, db, current_user, employee_action=True)
    _require_unresolved_ticket(ticket)
    conversation = _find_conversation(ticket_id, db)
    if conversation is None or conversation.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="This AI conversation is not active")
    article, decision = _article_and_decision(ticket, db)
    db.add(AIResolutionMessage(conversation_id=conversation.id, speaker="EMPLOYEE", author_id=current_user.id, body=payload.body))
    conversation.updated_at = datetime.now(timezone.utc)
    if not decision.eligible:
        history = db.scalars(
            select(AIResolutionMessage)
            .where(AIResolutionMessage.conversation_id == conversation.id)
            .order_by(AIResolutionMessage.created_at.asc(), AIResolutionMessage.id.asc())
        ).all()
        db.add(
            AIResolutionMessage(
                conversation_id=conversation.id,
                speaker="AI",
                body=BasicAssistanceService.reply(ticket, article, history),
            )
        )
        db.commit()
        return _response(ticket, conversation, db)
    if article is None:
        return _persist_escalation(ticket, conversation, decision.reason, db)
    db.commit()
    return _generate_assistant_reply(ticket, conversation, article, db)


@router.post("/{ticket_id}/ai-resolution/confirm", response_model=AIResolutionResponse)
def confirm_ai_resolution(
    ticket_id: int,
    payload: AIResolutionConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIResolutionResponse:
    ticket = _require_ticket(ticket_id, db, current_user, employee_action=True)
    _require_unresolved_ticket(ticket)
    conversation = _find_conversation(ticket_id, db)
    has_ai_reply = conversation is not None and db.scalar(
        select(AIResolutionMessage.id).where(
            AIResolutionMessage.conversation_id == conversation.id,
            AIResolutionMessage.speaker == "AI",
        )
    ) is not None
    if conversation is None or conversation.status != "ACTIVE" or not has_ai_reply:
        raise HTTPException(status_code=409, detail="An active AI-guided resolution is required")
    article, decision = _article_and_decision(ticket, db)
    if not decision.eligible or article is None or conversation.provider_model is None:
        raise HTTPException(status_code=409, detail="Only an eligible guided-resolution conversation can resolve a ticket")
    if ticket.status not in _RESOLVABLE_STATUSES:
        raise HTTPException(status_code=409, detail="Ticket cannot be resolved from its current status")

    now = datetime.now(timezone.utc)
    old_status = ticket.status
    ticket.status = TicketStatus.RESOLVED
    ticket.resolved_at = now
    ticket.closed_at = None
    ticket.updated_at = now
    conversation.status = "RESOLVED"
    conversation.updated_at = now
    db.add(
        TicketStatusHistory(
            ticket_id=ticket.id,
            old_status=old_status,
            new_status=TicketStatus.RESOLVED,
            changed_by_id=current_user.id,
            note="Employee confirmed that the AI-guided troubleshooting resolved the issue.",
        )
    )
    db.commit()
    db.refresh(ticket)
    return _response(ticket, conversation, db)


@router.post("/{ticket_id}/ai-resolution/escalate", response_model=AIResolutionResponse)
def escalate_ai_resolution(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AIResolutionResponse:
    ticket = db.scalar(select(Ticket).where(Ticket.id == ticket_id).with_for_update(of=Ticket))
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    _require_ticket_access(ticket, current_user, db)
    if current_user.role != UserRole.EMPLOYEE or ticket.creator_id != current_user.id:
        raise HTTPException(status_code=403, detail="Only the ticket's employee can use AI resolution actions")
    _require_unresolved_ticket(ticket)
    if ticket.assigned_team_id is None:
        raise HTTPException(status_code=409, detail="This ticket must be assigned to a support team before human handoff")
    conversation = db.scalar(
        select(AIResolutionConversation)
        .where(AIResolutionConversation.ticket_id == ticket_id)
        .with_for_update()
    )
    if conversation is None:
        raise HTTPException(status_code=409, detail="This AI conversation is not active")
    existing = db.scalar(
        select(AIResolutionEscalation).where(AIResolutionEscalation.conversation_id == conversation.id)
    )
    if conversation.status == "ESCALATED" and existing is not None:
        return _response(ticket, conversation, db)
    if conversation.status != "ACTIVE":
        raise HTTPException(status_code=409, detail="This AI conversation is not active")
    try:
        return _persist_escalation(
            ticket,
            conversation,
            "EMPLOYEE_REQUESTED_HUMAN_SUPPORT",
            db,
            requested_by_employee_id=current_user.id,
            source="EMPLOYEE",
        )
    except IntegrityError:
        # The unique conversation constraint makes retries/concurrent posts idempotent.
        db.rollback()
        ticket = db.get(Ticket, ticket_id)
        conversation = _find_conversation(ticket_id, db)
        existing = (
            db.scalar(
                select(AIResolutionEscalation).where(AIResolutionEscalation.conversation_id == conversation.id)
            )
            if conversation is not None
            else None
        )
        if ticket is not None and conversation is not None and existing is not None:
            _require_unresolved_ticket(ticket)
            return _response(ticket, conversation, db)
        raise HTTPException(status_code=409, detail="The conversation could not be escalated")


@router.get(
    "/{ticket_id}/ai-resolution/escalations",
    response_model=list[AIResolutionEscalationResponse],
)
def get_ai_resolution_escalations(
    ticket_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AIResolutionEscalationResponse]:
    ticket = _require_ticket(ticket_id, db, current_user, employee_action=False)
    if current_user.role not in {UserRole.SUPPORT_AGENT, UserRole.ADMIN}:
        raise HTTPException(status_code=403, detail="Only authorized support agents can view escalation history")
    rows = db.scalars(
        select(AIResolutionEscalation)
        .where(AIResolutionEscalation.ticket_id == ticket.id)
        .order_by(AIResolutionEscalation.created_at.asc(), AIResolutionEscalation.id.asc())
    ).all()
    return [
        AIResolutionEscalationResponse(
            id=row.id,
            ticket_id=row.ticket_id,
            conversation_id=row.conversation_id,
            requested_by_employee_id=row.requested_by_employee_id,
            requested_by_employee_name=(
                db.get(User, row.requested_by_employee_id).name
                if row.requested_by_employee_id is not None
                and db.get(User, row.requested_by_employee_id) is not None
                else None
            ),
            source=row.source,
            reason=row.reason,
            status=row.status,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
        for row in rows
    ]
