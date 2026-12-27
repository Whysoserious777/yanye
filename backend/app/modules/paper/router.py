from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from pydantic import ValidationError
from starlette.datastructures import UploadFile

from app.common.dependencies import Db, User
from app.common.pagination import Pagination
from app.core.config import FILE_LIMIT
from app.core.exceptions import fail
from app.modules.paper.schema import Metadata
from app.modules.storage.schema import PdfInput

from . import service

router = APIRouter(tags=["论文管理"])


# 同时接受仅题录 JSON 和带原件的表单，显式描述动态解析的请求体。
def upload_schema(version=False):
    fields = {} if version else Metadata.model_json_schema()["properties"]
    fields["file"] = {"type": "string", "format": "binary", "description": "PDF 原件"}
    form = {"type": "object", "properties": fields}
    if version:
        form["required"] = ["file"]
    content = {"multipart/form-data": {"schema": form}}
    if not version:
        content["application/json"] = {"schema": Metadata.model_json_schema()}
    return {"requestBody": {"required": True, "content": content}}


async def upload_data(request: Request):
    if (
        request.headers.get("content-type", "").startswith("multipart/")
        and not request.headers.get("content-length", "").isdigit()
    ):
        fail(411, "LENGTH_REQUIRED", "上传 PDF 时请提供请求体长度")
    try:
        if request.headers.get("content-type", "").startswith("application/json"):
            try:
                raw = await request.json()
            except ValueError:
                fail(422, "INVALID_METADATA", "题录格式不正确")
            if not isinstance(raw, dict):
                fail(422, "INVALID_METADATA", "请输入题录")
        else:
            raw = dict(await request.form(max_files=1, max_fields=16))
        file = raw.pop("file", None)
        if file is not None and not isinstance(file, UploadFile):
            fail(422, "INVALID_FILE", "请选择 PDF 文件")
        if file and file.size and file.size > FILE_LIMIT:
            fail(413, "FILE_TOO_LARGE", "单文件超过大小上限")
        try:
            meta = Metadata.model_validate({k: v for k, v in raw.items() if v != ""})
        except ValidationError:
            fail(422, "INVALID_METADATA", "请检查题录格式")
        yield meta, PdfInput(file.file, file.filename) if file else None
    finally:
        await request.close()


Upload = Annotated[tuple[Metadata, PdfInput | None], Depends(upload_data)]


@router.get("/papers", summary="查询论文列表")
def papers(user: User, db: Db, page: Pagination):
    return service.papers(user, db, page)


@router.get("/papers/{paper_id}", summary="查看论文详情")
def paper_detail(paper_id: UUID, user: User, db: Db):
    return service.paper_detail(paper_id, user, db)


@router.get("/papers/{paper_id}/versions", summary="查看历史版本")
def versions(paper_id: UUID, user: User, db: Db, page: Pagination):
    return service.versions(paper_id, user, db, page)


@router.get("/versions/{version_id}/file", summary="阅读指定版本的原文")
def read_file(version_id: UUID, user: User, db: Db):
    return FileResponse(
        service.read_file(version_id, user, db),
        media_type="application/pdf",
        filename="paper.pdf",
        content_disposition_type="inline",
    )


@router.post(
    "/papers",
    status_code=201,
    openapi_extra=upload_schema(),
    summary="保存题录或上传论文",
)
def add_paper(user: User, db: Db, data: Upload):
    return service.add_paper(user, db, data)


@router.patch("/papers/{paper_id}", summary="编辑论文题录")
def edit_paper(paper_id: UUID, meta: Metadata, user: User, db: Db):
    return service.edit_paper(paper_id, meta, user, db)


@router.post(
    "/papers/{paper_id}/versions",
    status_code=201,
    openapi_extra=upload_schema(True),
    summary="上传新版本",
)
def add_version(paper_id: UUID, user: User, db: Db, data: Upload):
    return service.add_version(paper_id, user, db, data)
