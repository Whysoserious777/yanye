from uuid import UUID

from fastapi import APIRouter, Request

from app.common.dependencies import Db, User
from app.modules.llm.router import credential

from . import service
from .schema import Choice, RequestData

router = APIRouter(tags=["课题研究"])


@router.get("/projects/{project}/research")
def history(project: UUID, db: Db, user: User):
    return service.history(db, user, project)


@router.post("/research/preview")
def preview(data: RequestData, db: Db, user: User):
    return service.preview(db, user, data)


@router.post("/research")
def start(data: RequestData, db: Db, user: User, request: Request):
    return service.start(
        db,
        user,
        data,
        None if data.search_only else credential(request),
        request.state.login_session.id,
    )


@router.put("/ideas/{job_id}/choice")
def choice(job_id: UUID, data: Choice, db: Db, user: User):
    return service.choose(db, user, job_id, data.version)
