from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field

from app.common.dependencies import Db, User
from app.modules.parsing.schema import Approval
from app.modules.search.schema import Hit

from . import service

router = APIRouter(tags=["个人知识库"])


class Question(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    query: str = Field(min_length=1, max_length=1000)


class Ranking(Question):
    items: list[Hit] = Field(min_length=1, max_length=50)


@router.post("/search/rank")
def rank(data: Ranking, user: User, db: Db):
    return service.rank(data, user, db)


@router.post("/knowledge/search")
def search(data: Question, db: Db, user: User):
    return service.search(data, db, user)


@router.get("/versions/{version_id}/index")
def status(version_id: UUID, db: Db, user: User):
    return service.status(version_id, db, user)


@router.post("/versions/{version_id}/index")
def submit(
    version_id: UUID,
    data: Approval,
    db: Db,
    user: User,
    idempotency_key: Annotated[UUID, Header()],
):
    return service.submit(version_id, data, db, user, idempotency_key)
