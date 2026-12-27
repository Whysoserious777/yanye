from fastapi import APIRouter

from app.common.dependencies import Db, User
from app.common.pagination import Pagination

from . import service

router = APIRouter(tags=["存储管理"])


@router.get("/me/storage", summary="查询个人存储空间")
def storage(user: User, db: Db, page: Pagination):
    return service.storage(user, db, page)
