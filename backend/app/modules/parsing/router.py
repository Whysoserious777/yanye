from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header

from app.common.dependencies import Db, User
from app.common.pagination import Pagination

from . import service
from .schema import Approval

router = APIRouter(tags=["论文解析"])


@router.get("/me/mineru")
def preference(db: Db, user: User):
    return {"remembered": bool(service.grant(db, user))}


@router.post("/me/mineru/revoke")
def revoke(db: Db, user: User):
    return service.revoke(db, user)


@router.get("/versions/{version_id}/parse")
def status(
    version_id: UUID, db: Db, user: User, page: Pagination, status_only: bool = False
):
    return service.status(db, user, version_id, None if status_only else page)


@router.post("/versions/{version_id}/parse")
def submit(
    version_id: UUID,
    data: Approval,
    db: Db,
    user: User,
    idempotency_key: Annotated[UUID, Header()],
):
    return service.submit(db, user, version_id, data, idempotency_key)
