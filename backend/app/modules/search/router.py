from uuid import UUID

from fastapi import APIRouter

from app.common.dependencies import Db, User
from app.modules.search.schema import Hit, Query

from . import service

router = APIRouter(tags=["论文检索"])


@router.post("/search", summary="检索学术论文")
def search(data: Query, user: User, db: Db):
    return service.search(data, user, db)


@router.post("/search/save", summary="收藏论文并尝试下载全文")
def save(hit: Hit, user: User, db: Db):
    return service.save(hit, user, db)


@router.post("/papers/{paper_id}/fetch", summary="重新获取公开全文")
def retry_fetch(paper_id: UUID, user: User, db: Db):
    return service.retry_fetch(paper_id, user, db)
