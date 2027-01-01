from uuid import UUID

from fastapi import APIRouter, Request, Response

from app.common.dependencies import Db, User
from app.core.exceptions import fail
from app.modules.llm.router import credential

from . import pdf, service, worker
from .schema import RequestRange, Submit

router = APIRouter(prefix="/versions/{vid}/translation", tags=["论文翻译"])


@router.get("")
def read(vid: UUID, user: User, db: Db, brief: bool = False):
    return service.read(db, user, vid, brief)


@router.post("/preview")
def estimate(vid: UUID, data: RequestRange, user: User, db: Db):
    return service.preview(db, user, vid, data)


@router.post("", status_code=202)
def translate(vid: UUID, data: Submit, user: User, db: Db, request: Request):
    return worker.submit(
        db, user, vid, data, request.state.login_session.id, credential(request)
    )


@router.get("/visuals/{index}")
def visual(vid: UUID, index: int, user: User, db: Db):
    return Response(
        service.visual(db, user, vid, index),
        media_type="image/jpeg",
        headers={"Cache-Control": "private, no-store"},
    )


@router.get("/pdf")
def download(vid: UUID, user: User, db: Db, first: int = 1, last: int | None = None):
    result = service.read(db, user, vid)
    if last is None:
        last = result["total"]
    if not 1 <= first <= last <= result["total"]:
        fail(422, "INVALID_RANGE", "请检查段落范围")
    items = result["items"][first - 1 : last]
    if any(not row["text"] for row in items):
        fail(409, "INCOMPLETE", "该范围尚未翻译完成")
    return Response(
        pdf.render(
            items,
            service.original(db, user, vid)
            if any(r["visuals"] for r in items)
            else None,
        ),
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=translation.pdf"},
    )
