from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from database import get_db
from auth import get_current_user, require_agent
from models import Team, TeamMember, Ticket, TicketPriority, TicketStatus, User, UserRole
from schemas.teams import TeamAgentMembershipResponse, TeamAgentResponse, TeamResponse
from schemas.tickets import TicketResponse
from routers.tickets import _ticket_response


router = APIRouter(prefix="/api/teams", tags=["teams"])
CategoryFilter = Literal["Network", "Security", "Software", "Other"]
SortOrder = Literal["newest", "oldest", "priority"]


@router.get(
    "",
    response_model=list[TeamResponse],
    summary="List teams",
    description="List teams alphabetically. Available to support agents and administrators.",
    response_description="The teams visible to the caller.",
    responses={401: {"description": "Authentication is required."}, 403: {"description": "The caller is not a support agent or administrator."}},
)
def list_teams(current_user: User = Depends(require_agent), db: Session = Depends(get_db)) -> list[Team]:
    if current_user.role not in (UserRole.SUPPORT_AGENT, UserRole.ADMIN):
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    statement = select(Team).order_by(Team.name.asc())
    return list(db.scalars(statement).all())


@router.get(
    "/{team_id}/agents",
    response_model=list[TeamAgentResponse],
    summary="List eligible agents for a team",
    description="Return active support agents in the requested team and their team memberships. Agents must belong to the requested team; administrators may inspect any team.",
    responses={401: {"description": "Authentication is required."}, 403: {"description": "The caller cannot inspect this team's membership."}, 404: {"description": "The team does not exist."}},
)
def list_team_agents(
    team_id: int,
    current_user: User = Depends(require_agent),
    db: Session = Depends(get_db),
) -> list[TeamAgentResponse]:
    if db.get(Team, team_id) is None:
        raise HTTPException(status_code=404, detail=f"Team {team_id} not found")
    if current_user.role != UserRole.ADMIN and db.scalar(select(TeamMember.team_id).where(
        TeamMember.team_id == team_id,
        TeamMember.user_id == current_user.id,
    )) is None:
        raise HTTPException(status_code=403, detail="You are not a member of this team")

    agents = db.execute(
        select(User.id, User.name)
        .join(TeamMember, TeamMember.user_id == User.id)
        .where(
            TeamMember.team_id == team_id,
            User.role == UserRole.SUPPORT_AGENT,
            User.active.is_(True),
        )
        .order_by(User.name.asc(), User.id.asc())
    ).all()
    if not agents:
        return []
    agent_ids = [agent.id for agent in agents]
    membership_rows = db.execute(
        select(TeamMember.user_id, Team.id.label("team_id"), Team.name.label("team_name"))
        .join(Team, Team.id == TeamMember.team_id)
        .where(TeamMember.user_id.in_(agent_ids))
        .order_by(Team.name.asc(), Team.id.asc())
    ).all()
    memberships: dict[int, list[TeamAgentMembershipResponse]] = {agent_id: [] for agent_id in agent_ids}
    for membership in membership_rows:
        memberships[membership.user_id].append(TeamAgentMembershipResponse(
            team_id=membership.team_id,
            team_name=membership.team_name,
        ))
    return [TeamAgentResponse(id=agent.id, name=agent.name, memberships=memberships[agent.id]) for agent in agents]


@router.get(
    "/{team_id}/tickets",
    response_model=list[TicketResponse],
    summary="List tickets for a team",
    description="Return tickets assigned to a team, with optional status, priority, category, and ordering filters. Support agents must belong to the team; administrators can view any team.",
    response_description="The matching team tickets.",
    responses={401: {"description": "Authentication is required."}, 403: {"description": "The caller cannot access this team's tickets."}, 404: {"description": "The team does not exist."}, 422: {"description": "A path or query parameter is invalid."}},
)
def list_team_tickets(
    team_id: int,
    status: TicketStatus | None = Query(default=None),
    priority: TicketPriority | None = Query(default=None),
    category: CategoryFilter | None = Query(default=None),
    sort: SortOrder = Query(default="newest"),
    current_user: User | None = Depends(require_agent),
    db: Session = Depends(get_db),
) -> list[TicketResponse]:
    if isinstance(current_user, User) and current_user.role == UserRole.EMPLOYEE:
        raise HTTPException(status_code=403, detail="Insufficient permissions")
    if isinstance(current_user, User) and current_user.role != UserRole.ADMIN and db.scalar(
        select(TeamMember).where(TeamMember.team_id == team_id, TeamMember.user_id == current_user.id)
    ) is None:
        raise HTTPException(status_code=403, detail="You are not a member of this team")
    team = db.get(Team, team_id)
    if team is None:
        raise HTTPException(status_code=404, detail=f"Team {team_id} not found")

    statement = select(Ticket).where(Ticket.assigned_team_id == team_id)
    if status is not None:
        statement = statement.where(Ticket.status == status)
    if priority is not None:
        statement = statement.where(Ticket.priority == priority)
    if category is not None:
        statement = statement.where(Ticket.category == category)

    if sort == "oldest":
        statement = statement.order_by(Ticket.created_at.asc())
    elif sort == "priority":
        priority_rank = case(
            (Ticket.priority == TicketPriority.URGENT, 4),
            (Ticket.priority == TicketPriority.HIGH, 3),
            (Ticket.priority == TicketPriority.MEDIUM, 2),
            (Ticket.priority == TicketPriority.LOW, 1),
            else_=0,
        )
        statement = statement.order_by(priority_rank.desc(), Ticket.created_at.desc())
    else:
        statement = statement.order_by(Ticket.created_at.desc())

    return [_ticket_response(ticket, db) for ticket in db.scalars(statement).all()]
