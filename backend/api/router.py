from fastapi import APIRouter

from backend.api.v1.ai import router as ai_router
from backend.api.v1.analyses import router as analysis_router
from backend.api.v1.auth import router as auth_router
from backend.api.v1.chats import router as chat_router
from backend.api.v1.github import router as github_router
from backend.api.v1.github_explorer import router as github_explorer_router
from backend.api.v1.knowledge_tools import router as knowledge_tools_router
from backend.api.v1.lite import router as lite_router
from backend.api.v1.monitoring import router as monitoring_router
from backend.api.v1.patch_tools import router as patch_tools_router
from backend.api.v1.repositories import router as repositories_router
from backend.api.v1.reviews import router as review_router
from backend.api.v1.system import router as system_router
from backend.api.v1.workspaces import router as workspace_router

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(system_router, prefix="/system")

api_router.include_router(auth_router)

api_router.include_router(workspace_router)


api_router.include_router(repositories_router)

api_router.include_router(github_router)
api_router.include_router(github_explorer_router)

api_router.include_router(analysis_router)

api_router.include_router(ai_router)


api_router.include_router(lite_router)
api_router.include_router(review_router)
api_router.include_router(chat_router)


api_router.include_router(knowledge_tools_router)

api_router.include_router(patch_tools_router)

api_router.include_router(monitoring_router)
