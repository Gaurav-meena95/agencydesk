import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_context
from app.core.database import get_db
from app.core.rate_limit import enforce_ai_rate_limit
from app.schemas.agent import AgentPlanRequest, AgentRunResponse
from app.schemas.auth import RequestContext
from app.services.agent_service import (
    approve_agent_run,
    create_agent_plan,
    get_agent_run_or_404,
    list_agent_runs,
    reject_agent_run,
)

router = APIRouter(
    prefix="/ai/agent",
    tags=["ai-agent"],
    dependencies=[Depends(enforce_ai_rate_limit)],
)


@router.post("/plan", response_model=AgentRunResponse, status_code=status.HTTP_201_CREATED)
def create_plan_endpoint(
    payload: AgentPlanRequest,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    run = create_agent_plan(db=db, ctx=ctx, payload=payload)
    return AgentRunResponse.model_validate(run, from_attributes=True)


@router.post("/{run_id}/approve", response_model=AgentRunResponse)
def approve_run_endpoint(
    run_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    run = approve_agent_run(db=db, ctx=ctx, run_id=run_id)
    return AgentRunResponse.model_validate(run, from_attributes=True)


@router.post("/{run_id}/reject", response_model=AgentRunResponse)
def reject_run_endpoint(
    run_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    run = reject_agent_run(db=db, ctx=ctx, run_id=run_id)
    return AgentRunResponse.model_validate(run, from_attributes=True)


@router.get("/runs", response_model=list[AgentRunResponse])
def list_runs_endpoint(
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> list[AgentRunResponse]:
    runs = list_agent_runs(db=db, ctx=ctx)
    return [AgentRunResponse.model_validate(r, from_attributes=True) for r in runs]


@router.get("/{run_id}", response_model=AgentRunResponse)
def get_run_endpoint(
    run_id: uuid.UUID,
    ctx: RequestContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AgentRunResponse:
    run = get_agent_run_or_404(db=db, ctx=ctx, run_id=run_id)
    return AgentRunResponse.model_validate(run, from_attributes=True)
