import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_context, require_roles
from app.core.database import get_db
from app.models.identity import MembershipRole
from app.schemas.auth import RequestContext
from app.schemas.project import (
    ClientCreateRequest,
    ClientResponse,
    ProjectCreateRequest,
    ProjectMemberAssignRequest,
    ProjectResponse,
)
from app.services.project_service import (
    assign_project_member,
    create_client,
    create_project,
    get_project_or_404,
    list_clients,
    list_projects,
)

clients_router = APIRouter(prefix="/clients", tags=["clients"])
projects_router = APIRouter(prefix="/projects", tags=["projects"])


@clients_router.post("", response_model=ClientResponse, status_code=status.HTTP_201_CREATED)
def create_client_endpoint(
    payload: ClientCreateRequest,
    ctx: RequestContext = Depends(require_roles(MembershipRole.AGENCY_ADMIN)),
    db: Session = Depends(get_db),
) -> ClientResponse:
    client = create_client(db=db, ctx=ctx, payload=payload)
    return ClientResponse.model_validate(client, from_attributes=True)


@clients_router.get("", response_model=list[ClientResponse])
def list_clients_endpoint(
    ctx: RequestContext = Depends(
        require_roles(MembershipRole.AGENCY_ADMIN, MembershipRole.AGENCY_MEMBER)
    ),
    db: Session = Depends(get_db),
) -> list[ClientResponse]:
    return [
        ClientResponse.model_validate(c, from_attributes=True)
        for c in list_clients(db=db, ctx=ctx)
    ]


@projects_router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project_endpoint(
    payload: ProjectCreateRequest,
    ctx: RequestContext = Depends(require_roles(MembershipRole.AGENCY_ADMIN)),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = create_project(db=db, ctx=ctx, payload=payload)
    return ProjectResponse.model_validate(project, from_attributes=True)


@projects_router.get("", response_model=list[ProjectResponse])
def list_projects_endpoint(
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[ProjectResponse]:
    return [
        ProjectResponse.model_validate(p, from_attributes=True)
        for p in list_projects(db=db, ctx=ctx)
    ]


@projects_router.get("/{project_id}", response_model=ProjectResponse)
def get_project_endpoint(
    project_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> ProjectResponse:
    project = get_project_or_404(db=db, ctx=ctx, project_id=project_id)
    return ProjectResponse.model_validate(project, from_attributes=True)


@projects_router.post("/{project_id}/members", status_code=status.HTTP_204_NO_CONTENT)
def assign_project_member_endpoint(
    project_id: uuid.UUID,
    payload: ProjectMemberAssignRequest,
    ctx: RequestContext = Depends(require_roles(MembershipRole.AGENCY_ADMIN)),
    db: Session = Depends(get_db),
) -> None:
    assign_project_member(
        db=db,
        ctx=ctx,
        project_id=project_id,
        user_id=payload.user_id,
    )
