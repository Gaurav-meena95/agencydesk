import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.identity import Client, Membership, MembershipRole
from app.models.work import Project, ProjectMember
from app.repositories.visibility import visible_projects_stmt
from app.schemas.auth import RequestContext
from app.schemas.project import ClientCreateRequest, ProjectCreateRequest


# Create a client organization inside the caller's agency.
def create_client(
    db: Session,
    ctx: RequestContext,
    payload: ClientCreateRequest,
) -> Client:
    client = Client(
        agency_id=ctx.agency_id,
        name=payload.name.strip(),
    )
    db.add(client)
    db.commit()
    db.refresh(client)
    return client


# List all clients in the caller's agency.
def list_clients(db: Session, ctx: RequestContext) -> list[Client]:
    return list(
        db.scalars(
            select(Client)
            .where(Client.agency_id == ctx.agency_id)
            .order_by(Client.created_at.asc(), Client.id.asc())
        ).all()
    )


# Create a project under a client belonging to the same agency.
def create_project(
    db: Session,
    ctx: RequestContext,
    payload: ProjectCreateRequest,
) -> Project:
    client = db.scalar(
        select(Client).where(
            Client.id == payload.client_id,
            Client.agency_id == ctx.agency_id,
        )
    )
    if client is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Client not found",
        )

    project = Project(
        agency_id=ctx.agency_id,
        client_id=payload.client_id,
        name=payload.name.strip(),
        description=payload.description,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


# List projects visible to the caller using the shared visibility policy.
def list_projects(db: Session, ctx: RequestContext) -> list[Project]:
    stmt = visible_projects_stmt(ctx).order_by(
        Project.created_at.asc(), Project.id.asc()
    )
    return list(db.scalars(stmt).all())


# Fetch a single visible project or return 404 (prevents cross-tenant existence leaks).
def get_project_or_404(
    db: Session,
    ctx: RequestContext,
    project_id: uuid.UUID,
) -> Project:
    project = db.scalar(
        visible_projects_stmt(ctx).where(Project.id == project_id)
    )
    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )
    return project


# Assign an active staff member of the same agency to a project.
def assign_project_member(
    db: Session,
    ctx: RequestContext,
    project_id: uuid.UUID,
    user_id: uuid.UUID,
) -> None:
    get_project_or_404(db=db, ctx=ctx, project_id=project_id)

    membership = db.scalar(
        select(Membership).where(
            Membership.agency_id == ctx.agency_id,
            Membership.user_id == user_id,
            Membership.is_active.is_(True),
            Membership.role.in_(
                (MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
            ),
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active staff member not found in this agency",
        )

    existing = db.scalar(
        select(ProjectMember).where(
            ProjectMember.agency_id == ctx.agency_id,
            ProjectMember.project_id == project_id,
            ProjectMember.user_id == user_id,
        )
    )
    if existing is None:
        db.add(
            ProjectMember(
                agency_id=ctx.agency_id,
                project_id=project_id,
                user_id=user_id,
            )
        )
        db.commit()
