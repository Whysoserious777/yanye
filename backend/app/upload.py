import hashlib
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select
from starlette.datastructures import UploadFile

from .auth import Db, User, fail
from .config import FILE_LIMIT, FILE_ROOT, STORAGE_LIMIT
from .db import (
    CurrentVersion,
    FileObject,
    Paper,
    PaperSource,
    PaperVersion,
    lock_owner,
    new_id,
    now,
)
from .library import owned, paper_view

router = APIRouter()


class Metadata(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    title: str | None = Field(None, min_length=1, max_length=500)
    authors: str = Field("", max_length=5000)
    year: int | None = Field(None, ge=1, le=9999)
    doi: str | None = Field(None, max_length=300)
    source: str | None = Field(None, max_length=80)
    source_id: str | None = Field(None, max_length=300)

    @field_validator("doi", "source")
    @classmethod
    def normalize(cls, value, info):
        value = (value or "").lower()
        if info.field_name == "doi":
            for prefix in (
                "https://doi.org/",
                "https://dx.doi.org/",
                "http://doi.org/",
                "doi:",
            ):
                value = value.removeprefix(prefix).strip()
        return value or None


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
        yield meta, file
    finally:
        await request.close()


Upload = Annotated[tuple[Metadata, UploadFile | None], Depends(upload_data)]


def locate_file(db, user, upload):
    if not upload:
        lock_owner(db, user.id)
        return None, None
    stream = upload.file
    digest = hashlib.sha256()
    if stream.read(5) != b"%PDF-":
        fail(422, "INVALID_PDF", "请选择有效的 PDF 文件")
    stream.seek(0)
    while chunk := stream.read(1024 * 1024):
        digest.update(chunk)
    size = stream.tell()
    if size > FILE_LIMIT:
        fail(413, "FILE_TOO_LARGE", "单文件超过大小上限")
    stream.seek(max(0, size - 1024))
    if b"%%EOF" not in stream.read():
        fail(422, "INVALID_PDF", "PDF 内容不完整")
    stream.seek(0)
    fingerprint = digest.hexdigest()
    lock_owner(db, user.id)
    existing = db.scalar(
        select(FileObject).where(
            FileObject.owner_id == user.id, FileObject.digest == fingerprint
        )
    )
    if existing:
        return existing, False
    if user.used_bytes + size > STORAGE_LIMIT:
        fail(
            413,
            "QUOTA_EXCEEDED",
            f"剩余 {max(0, STORAGE_LIMIT - user.used_bytes)} 字节，本次需要 {size} 字节",
        )
    return FileObject(
        owner_id=user.id,
        digest=fingerprint,
        size_bytes=size,
        storage_key=f"{user.id}/{new_id()}.pdf",
    ), True


def identify(db, user, meta):
    if bool(meta.source) != bool(meta.source_id):
        fail(422, "INVALID_SOURCE", "来源和来源编号需同时提供")
    doi_paper = (
        db.scalar(select(Paper).where(Paper.owner_id == user.id, Paper.doi == meta.doi))
        if meta.doi
        else None
    )
    source = (
        db.scalar(
            select(PaperSource).where(
                PaperSource.owner_id == user.id,
                PaperSource.source == meta.source,
                PaperSource.source_id == meta.source_id,
            )
        )
        if meta.source
        else None
    )
    source_paper = db.get(Paper, source.paper_id) if source else None
    if (
        source_paper
        and meta.doi
        and (
            (doi_paper and doi_paper.id != source_paper.id)
            or source_paper.doi not in (None, meta.doi)
        )
    ):
        fail(409, "IDENTITY_CONFLICT", "DOI 与来源编号指向不同论文")
    return doi_paper or source_paper, source


def attach_source(db, user, paper, meta, source):
    if meta.source and not source:
        db.add(
            PaperSource(
                owner_id=user.id,
                paper_id=paper.id,
                source=meta.source,
                source_id=meta.source_id,
            )
        )
    if meta.doi and not paper.doi:
        paper.doi = meta.doi


def save_version(db, user, paper, file, is_new, upload):
    if is_new:
        db.add(file)
        user.used_bytes += file.size_bytes
        db.flush()
    elif db.scalar(
        select(PaperVersion.id).where(
            PaperVersion.paper_id == paper.id, PaperVersion.file_id == file.id
        )
    ):
        return
    previous = db.get(CurrentVersion, paper.id)
    number = db.get(PaperVersion, previous.version_id).version_no + 1 if previous else 1
    filename = Path((upload.filename or "paper.pdf").replace("\\", "/")).name[:255]
    version = PaperVersion(
        owner_id=user.id,
        paper_id=paper.id,
        file_id=file.id,
        version_no=number,
        filename=filename,
    )
    db.add(version)
    db.flush()
    if previous:
        previous.version_id = version.id
    else:
        db.add(
            CurrentVersion(owner_id=user.id, paper_id=paper.id, version_id=version.id)
        )
    paper.updated_at = now()
    db.flush()
    if is_new:
        # 仅写入服务端生成的路径，文件成功落盘后才提交数据库事务。
        path = FILE_ROOT / file.storage_key
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            while chunk := upload.file.read(1024 * 1024):
                output.write(chunk)


@router.post("/papers", status_code=201, openapi_extra=upload_schema())
def add_paper(user: User, db: Db, data: Upload):
    meta, upload = data
    file, is_new = locate_file(db, user, upload)
    paper, source = identify(db, user, meta)
    # 直接上传已有文件时复用对应论文；不同的明确题录标识不以题名自动合并。
    if not paper and file and not is_new and not meta.doi and not meta.source:
        paper = db.scalar(
            select(Paper)
            .join(PaperVersion, PaperVersion.paper_id == Paper.id)
            .where(Paper.owner_id == user.id, PaperVersion.file_id == file.id)
            .order_by(Paper.created_at)
        )
    if not paper:
        title = meta.title or (
            Path(upload.filename or "未命名.pdf").stem[:500] if upload else None
        )
        if not title:
            fail(422, "TITLE_REQUIRED", "请输入题名或上传 PDF")
        paper = Paper(
            owner_id=user.id,
            title=title,
            authors=meta.authors,
            doi=meta.doi,
            year=meta.year,
        )
        db.add(paper)
        db.flush()
    attach_source(db, user, paper, meta, source)
    if file:
        save_version(db, user, paper, file, is_new, upload)
    db.commit()
    return paper_view(db, paper)


@router.patch("/papers/{paper_id}")
def edit_paper(paper_id: UUID, meta: Metadata, user: User, db: Db):
    lock_owner(db, user.id)
    paper = owned(db, user, Paper, paper_id)
    found, source = identify(db, user, meta)
    if found and found.id != paper.id:
        fail(409, "IDENTITY_CONFLICT", "该 DOI 或来源编号已被其他论文使用")
    if "title" in meta.model_fields_set and not meta.title:
        fail(422, "TITLE_REQUIRED", "请输入题名")
    for key, value in meta.model_dump(
        exclude_unset=True, exclude={"source", "source_id"}
    ).items():
        setattr(paper, key, value)
    attach_source(db, user, paper, meta, source)
    db.commit()
    return paper_view(db, paper)


@router.post(
    "/papers/{paper_id}/versions", status_code=201, openapi_extra=upload_schema(True)
)
def add_version(paper_id: UUID, user: User, db: Db, data: Upload):
    _, upload = data
    if not upload:
        fail(422, "FILE_REQUIRED", "请上传文件")
    paper = owned(db, user, Paper, paper_id)
    file, is_new = locate_file(db, user, upload)
    save_version(db, user, paper, file, is_new, upload)
    db.commit()
    return paper_view(db, paper)
