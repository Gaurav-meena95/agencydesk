from fastapi import APIRouter

from app.api.v1 import agent, ai, auth, collaboration, invites, members, projects, tasks

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(agent.router)
api_router.include_router(ai.router)
api_router.include_router(auth.router)
api_router.include_router(invites.router)
api_router.include_router(members.router)
api_router.include_router(projects.clients_router)
api_router.include_router(projects.projects_router)
api_router.include_router(tasks.router)
api_router.include_router(collaboration.router)
