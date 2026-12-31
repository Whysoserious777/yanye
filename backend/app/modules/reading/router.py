from uuid import UUID

from fastapi import APIRouter, Path, Query, Request

from app.common.dependencies import Db, User
from app.modules.llm.router import credential

from . import chat, service
from .schema import AskRequest, ConversationUpdate, Resume, SummaryRequest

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


@router.get("/versions/{version_id}/conversations")
def conversations(version_id: UUID, db: Db, user: User):
    return chat.listing(db, user, version_id)


@router.get("/versions/{version_id}/conversations/{cid}")
def conversation(version_id: UUID, cid: UUID, db: Db, user: User):
    return chat.detail(db, user, version_id, cid)


@router.patch("/versions/{version_id}/conversations/{cid}")
def update_conversation(
    version_id: UUID, cid: UUID, data: ConversationUpdate, db: Db, user: User
):
    return chat.update(db, user, version_id, cid, data)


@router.post(
    "/versions/{version_id}/conversations/{cid}/branches/{number}", status_code=201
)
def branch_conversation(
    version_id: UUID,
    cid: UUID,
    db: Db,
    user: User,
    number: int = Path(ge=1, le=2147483647),
):
    return chat.branch(db, user, version_id, cid, number)


@router.delete("/versions/{version_id}/conversations/{cid}", status_code=204)
def delete_conversation(
    version_id: UUID, cid: UUID, db: Db, user: User, expected_turns: int = Query(ge=0)
):
    chat.remove(db, user, version_id, cid, expected_turns)
