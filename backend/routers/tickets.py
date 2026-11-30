import logging
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from database import get_db
from auth import get_current_user, require_agent
from models import AIResolutionEscalation, AssignmentSource, KnowledgeBaseArticle, Team, TeamMember, Ticket, TicketAssignment, TicketFieldHistory, TicketPriority, TicketStatus, TicketStatusHistory, User, UserRole
from services.knowledge_base_service import HIGH_CONFIDENCE_THRESHOLD, LOW_CONFIDENCE_THRESHOLD
from schemas.tickets import TicketCreate, TicketResponse, TicketUpdateRequest
from tasks.ticket_tasks import process_ticket


logger = logging.getLogger(__name__)


def _ticket_response(ticket: Ticket, db: Session) -> TicketResponse:
    confidence = float(ticket.solution_confidence) if ticket.solution_confidence is not None else None
    low_confidence_match = (
        ticket.solution_status == "MATCHED"
        and confidence is not None
        and confidence < LOW_CONFIDENCE_THRESHOLD
    )
    solution_status = "NO_MATCH" if low_confidence_match else ticket.solution_status
    article_id = None if low_confidence_match else ticket.knowledge_article_id
    article = db.get(KnowledgeBaseArticle, article_id) if article_id else None
    escalation = db.scalar(
        select(AIResolutionEscalation)
        .where(AIResolutionEscalation.ticket_id == ticket.id)
        .order_by(AIResolutionEscalation.created_at.desc(), AIResolutionEscalation.id.desc())
    )
    escalation_requester = (
        db.get(User, escalation.requested_by_employee_id)
        if escalation is not None and escalation.requested_by_employee_id is not None
        else None
    )
    confidence_level = (
        "HIGH" if confidence is not None and confidence >= HIGH_CONFIDENCE_THRESHOLD
        else "MEDIUM" if confidence is not None and confidence >= LOW_CONFIDENCE_THRESHOLD and solution_status == "MATCHED"
        else "LOW" if low_confidence_match
        else None
    )
    return TicketResponse.model_validate(ticket).model_copy(update={
        "solution_status": solution_status,
        "suggested_solution": None if low_confidence_match else ticket.suggested_solution,
        "knowledge_article_id": article_id,
        "knowledge_article_title": article.title if article is not None else None,
        "solution_source": f"Prototype curated knowledge base: {article.title}" if article is not None else None,
        "solution_confidence_level": confidence_level,
        "ai_escalation_status": escalation.status if escalation is not None else None,
        "ai_escalation_reason": escalation.reason if escalation is not None else None,
        "ai_escalation_requested_at": escalation.created_at if escalation is not None else None,
        "ai_escalation_requested_by_employee_id": (
            escalation.requested_by_employee_id if escalation is not None else None
        ),
        "ai_escalation_requested_by_employee_name": (
            escalation_requester.name if escalation_requester is not None else None
        ),
    })


router = APIRouter(prefix="/api/tickets", tags=["tickets"])

_ALLOWED_STATUS_TRANSITIONS = {
    TicketStatus.NEW: {TicketStatus.ASSIGNED, TicketStatus.IN_PROGRESS, TicketStatus.WAITING_FOR_USER, TicketStatus.RESOLVED},
    TicketStatus.ASSIGNED: {TicketStatus.IN_PROGRESS, TicketStatus.WAITING_FOR_USER, TicketStatus.RESOLVED},
    TicketStatus.IN_PROGRESS: {TicketStatus.WAITING_FOR_USER, TicketStatus.RESOLVED},
    TicketStatus.WAITING_FOR_USER: {TicketStatus.IN_PROGRESS, TicketStatus.RESOLVED},
    TicketStatus.RESOLVED: {TicketStatus.IN_PROGRESS, TicketStatus.CLOSED},
    TicketStatus.CLOSED: set(),
}


def _ticket_for_update_query(ticket_id: int):
    return select(Ticket).where(Ticket.id == ticket_id).with_for_update(of=Ticket)


def _can_agent_access_ticket(ticket: Ticket, user: User, db: Session) -> bool:
    if user.role == UserRole.ADMIN:
        return True
    if ticket.assigned_agent_id == user.id:
        return True
    return ticket.assigned_team_id is not None and db.scalar(
        select(TeamMember).where(TeamMember.team_id == ticket.assigned_team_id, TeamMember.user_id == user.id)
    ) is not None


def _require_ticket_access(ticket: Ticket, user: User, db: Session, *, allow_employee: bool = True) -> None:
    if user.role == UserRole.ADMIN:
        return
    if user.role == UserRole.EMPLOYEE and allow_employee and ticket.creator_id == user.id:
        return
    if user.role == UserRole.SUPPORT_AGENT and _can_agent_access_ticket(ticket, user, db):
        return
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You are not authorized to access this ticket")


@router.get(
    "",
    response_model=list[TicketResponse],
    summary="List tickets",
    description="Return tickets visible to the current user. Employees see their own tickets, support agents see tickets assigned to their teams or themselves, and administrators can filter by creator.",
    response_description="Tickets ordered from newest to oldest.",
    responses={401: {"description": "Authentication is required."}, 403: {"description": "An employee requested another user's tickets."}},
)
def list_tickets(
    creator_id: int | None = Query(default=None, ge=1),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[TicketResponse]:
    statement = select(Ticket)
    if current_user.role == UserRole.EMPLOYEE:
        if creator_id is not None and creator_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employees can only view their own tickets")
        statement = statement.where(Ticket.creator_id == current_user.id)
    elif current_user.role == UserRole.SUPPORT_AGENT:
        team_ids = select(TeamMember.team_id).where(TeamMember.user_id == current_user.id)
        statement = statement.where(
            or_(Ticket.assigned_agent_id == current_user.id, Ticket.assigned_team_id.in_(team_ids))
        )
        if creator_id is not None:
            statement = statement.where(Ticket.creator_id == creator_id)
    elif creator_id is not None:
        statement = statement.where(Ticket.creator_id == creator_id)
    statement = statement.order_by(Ticket.created_at.desc())
    return [_ticket_response(ticket, db) for ticket in db.scalars(statement).all()]


@router.get(
    "/{ticket_id}",
    response_model=TicketResponse,
    summary="Get a ticket",
    description="Retrieve one ticket if the current user is allowed to access it.",
    response_description="The requested ticket.",
    responses={401: {"description": "Authentication is required."}, 403: {"description": "The user cannot access this ticket."}, 404: {"description": "The ticket does not exist."}},
)
def get_ticket(ticket_id: int, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> TicketResponse:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    _require_ticket_access(ticket, current_user, db)
    return _ticket_response(ticket, db)


@router.patch(
    "/{ticket_id}",
    response_model=TicketResponse,
    summary="Update a ticket",
    description="Apply the supplied ticket fields and optionally reassign the ticket to a team. Only an authorized support agent or administrator can update the ticket.",
    response_description="The updated ticket.",
    responses={400: {"description": "The request body failed validation."}, 401: {"description": "Authentication is required."}, 403: {"description": "The user cannot update this ticket."}, 404: {"description": "The ticket or requested team does not exist."}},
)
def update_ticket(
    ticket_id: int,
    payload: TicketUpdateRequest,
    db: Session = Depends(get_db),
    current_user: User | None = Depends(require_agent),
) -> TicketResponse:
    ticket = db.scalar(_ticket_for_update_query(ticket_id))
    if ticket is None:
        raise HTTPException(status_code=404, detail=f"Ticket {ticket_id} not found")
    if isinstance(current_user, User) and (
        current_user.role not in (UserRole.SUPPORT_AGENT, UserRole.ADMIN)
        or not _can_agent_access_ticket(ticket, current_user, db)
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only an authorized agent can update this ticket")

    updates = payload.model_dump(exclude_unset=True)
    previous_status = ticket.status
    status_changed = "status" in updates and updates["status"] != previous_status
    resolution_note = updates.pop("resolution_note", None)
    requested_status = updates.get("status")
    if status_changed and requested_status not in _ALLOWED_STATUS_TRANSITIONS[previous_status]:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ticket cannot transition from {previous_status.value} to {requested_status.value}",
        )
    if status_changed and requested_status == TicketStatus.RESOLVED and not resolution_note:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A meaningful resolution note is required to resolve this ticket",
        )
    requested_team_id = updates.pop("assigned_team_id", None)
    team_changed = "assigned_team_id" in payload.model_fields_set and requested_team_id != ticket.assigned_team_id
    requested_agent_id = updates.pop("assigned_agent_id", None)
    agent_changed = "assigned_agent_id" in payload.model_fields_set and requested_agent_id != ticket.assigned_agent_id
    assignment_reason = updates.pop("assignment_reason", None)
    if assignment_reason and not (team_changed or agent_changed):
        raise HTTPException(status_code=422, detail="An assignment reason requires an assignment change")

    try:
        now = datetime.now(timezone.utc)
        if team_changed or agent_changed:
            target_team_id = requested_team_id if team_changed else ticket.assigned_team_id
            target_agent_id = requested_agent_id if agent_changed else (None if team_changed else ticket.assigned_agent_id)
            team = db.get(Team, target_team_id) if target_team_id is not None else None
            if team_changed and target_team_id is None:
                raise HTTPException(status_code=422, detail="A ticket must remain assigned to a team")
            if target_team_id is not None and team is None:
                raise HTTPException(status_code=404, detail=f"Team {target_team_id} not found")
            if target_agent_id is not None:
                if target_team_id is None:
                    raise HTTPException(status_code=422, detail="An agent assignment requires an assigned team")
                member = db.scalar(select(TeamMember).where(
                    TeamMember.team_id == target_team_id,
                    TeamMember.user_id == target_agent_id,
                ))
                if member is None:
                    raise HTTPException(status_code=422, detail="The assigned agent must belong to the assigned team")
                agent = db.get(User, target_agent_id)
                if agent is None or not agent.active or agent.role != UserRole.SUPPORT_AGENT:
                    raise HTTPException(status_code=422, detail="The assigned user is not an active support agent")
            if isinstance(current_user, User) and current_user.role != UserRole.ADMIN and target_team_id is not None:
                membership = db.scalar(select(TeamMember).where(
                    TeamMember.team_id == target_team_id,
                    TeamMember.user_id == current_user.id,
                ))
                if membership is None:
                    raise HTTPException(status_code=403, detail="You are not authorized to assign tickets to this team")

            previous_agent_id = ticket.assigned_agent_id
            active_assignments = db.scalars(
                select(TicketAssignment).where(
                    TicketAssignment.ticket_id == ticket.id,
                    TicketAssignment.unassigned_at.is_(None),
                )
            ).all()
            for assignment in active_assignments:
                assignment.unassigned_at = now
            db.add(
                TicketAssignment(
                    ticket_id=ticket.id,
                    team_id=target_team_id,
                    agent_id=target_agent_id,
                    previous_agent_id=previous_agent_id,
                    source=AssignmentSource.HUMAN,
                    assigned_by_id=current_user.id if isinstance(current_user, User) else None,
                    reason=assignment_reason,
                    assigned_at=now,
                )
            )
            ticket.assigned_team_id = target_team_id
            ticket.assigned_team = team
            ticket.assigned_agent_id = target_agent_id
            escalation = db.scalar(
                select(AIResolutionEscalation)
                .where(AIResolutionEscalation.ticket_id == ticket.id)
                .with_for_update()
            )
            if escalation is not None:
                escalation.status = "OWNED" if target_agent_id is not None else "OPEN"
                escalation.updated_at = now

        for field, value in updates.items():
            old_value = getattr(ticket, field)
            setattr(ticket, field, value)
            if field in {"category", "subcategory", "priority"} and value != old_value:
                db.add(
                    TicketFieldHistory(
                        ticket_id=ticket.id,
                        field_name=field,
                        old_value=old_value.value if isinstance(old_value, TicketPriority) else old_value,
                        new_value=value.value if isinstance(value, TicketPriority) else value,
                        changed_by_id=current_user.id if isinstance(current_user, User) else None,
                    )
                )

        if updates or team_changed or agent_changed:
            ticket.updated_at = now
        if status_changed:
            new_status = updates["status"]
            if new_status == TicketStatus.RESOLVED:
                ticket.resolved_at = now
                ticket.closed_at = None
            elif new_status == TicketStatus.CLOSED:
                ticket.resolved_at = ticket.resolved_at or now
                ticket.closed_at = now
            elif previous_status == TicketStatus.RESOLVED:
                ticket.resolved_at = None
            db.add(
                TicketStatusHistory(
                    ticket_id=ticket.id,
                    old_status=previous_status,
                    new_status=new_status,
                    changed_by_id=current_user.id if isinstance(current_user, User) else None,
                    note=resolution_note if new_status == TicketStatus.RESOLVED else None,
                )
            )
        if updates or team_changed or agent_changed:
            db.commit()
            db.refresh(ticket)

        return _ticket_response(ticket, db)
    except Exception:
        db.rollback()
        raise


@router.post(
    "",
    response_model=TicketResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a ticket",
    description="Create a ticket for the authenticated user.",
    response_description="The created ticket, initially untriaged and in NEW status.",
    responses={401: {"description": "Authentication is required."}, 422: {"description": "The request body failed validation."}},
)
def create_ticket(
    payload: TicketCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> TicketResponse:
    try:
        ticket = Ticket(
            title=payload.title,
            description=payload.description,
            creator_id=current_user.id,
            category=None,
            subcategory=None,
            priority=TicketPriority.MEDIUM,
            status=TicketStatus.NEW,
        )

        db.add(ticket)
        db.commit()
        db.refresh(ticket)
    except Exception:
        db.rollback()
        raise

    try:
        process_ticket.delay(ticket.id)
    except Exception:
        # The ticket is already durable; Redis availability must not undo it.
        logger.exception("Could not enqueue ticket processing: ticket_id=%s", ticket.id)

    return _ticket_response(ticket, db)
