from uuid import UUID

from fastapi import APIRouter, Request

from app.common.dependencies import Db, User
from app.modules.llm.router import credential

from . import service
from .schema import AskRequest, Resume, SummaryRequest

router = APIRouter(tags=["阅读助手"])


@router.post("/versions/{version_id}/summary", status_code=202)
def summarize(
    version_id: UUID,
    data: SummaryRequest,
    db: Db,
    user: User,
    request: Request,
):
    return service.summary_submit(
        db,
        user,
        version_id,
        data,
        request.state.login_session.id,
        credential(request),
    )


@router.get("/versions/{version_id}/summary")
def summary(version_id: UUID, db: Db, user: User):
    return service.summary_state(db, user, version_id)


@router.post("/versions/{version_id}/ask")
def ask(
    version_id: UUID,
    data: AskRequest,
    db: Db,
    user: User,
    request: Request,
):
    return service.ask(
        db, user, version_id, data, credential(request), request.state.login_session.id
    )


@router.get("/operations/{op_id}")
def operation(op_id: UUID, db: Db, user: User):
    return service.operation(db, user, op_id)


@router.post("/operations/{op_id}/cancel")
def cancel(op_id: UUID, db: Db, user: User):
    return service.cancel(db, user, op_id)


@router.post("/operations/{op_id}/authorize-models")
def authorize(
    op_id: UUID,
    data: Resume,
    db: Db,
    user: User,
    request: Request,
):
    return service.authorize(
        db,
        user,
        op_id,
        data,
        request.state.login_session.id,
        credential(request),
    )


@router.get("/evidence/{evidence_id}")
def evidence(evidence_id: UUID, db: Db, user: User):
    return service.evidence(db, user, evidence_id)
