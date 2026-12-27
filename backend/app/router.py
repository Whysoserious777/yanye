from fastapi import APIRouter

from app.modules.auth.router import router as auth_router
from app.modules.llm.router import router as llm_router
from app.modules.paper.router import router as paper_router
from app.modules.project.router import router as project_router
from app.modules.search.router import router as search_router
from app.modules.storage.router import router as storage_router
from app.modules.user.router import router as user_router

router = APIRouter(prefix="/api/v1")
router.include_router(search_router)
router.include_router(llm_router)
router.include_router(auth_router)
router.include_router(user_router)
router.include_router(project_router)
router.include_router(paper_router)
router.include_router(storage_router)
