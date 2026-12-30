from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header

from app.common.dependencies import Db, User
from app.common.pagination import Pagination

from . import service
from .schema import Decision, Submission

router = APIRouter(prefix="/jobs", tags=["任务中心"])


@router.post("")
def submit(
    data: Submission, db: Db, user: User, idempotency_key: Annotated[UUID, Header()]
):
    return service.submit(db, user, data, idempotency_key)


@router.get("")
def listing(db: Db, user: User, page: Pagination):
    return service.listing(db, user, page)


@router.get("/{job_id}")
def detail(job_id: UUID, db: Db, user: User):
    return service.detail(db, user, job_id)


@router.post("/{job_id}/{action}")
def decide(
    job_id: UUID,
    action: Literal["cancel", "read", "retry", "continue"],
    data: Decision,
    db: Db,
    user: User,
):
    return service.decide(db, user, job_id, action, data)
