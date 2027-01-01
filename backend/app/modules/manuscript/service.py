"""课题材料与文稿，写入时按账号串行核对版本和配额。"""

import hashlib
import json
from io import BytesIO

from openpyxl.utils import get_column_letter

from app.core.config import FILE_LIMIT, STORAGE_LIMIT
from app.core.exceptions import fail
from app.infrastructure.database.base import new_id
from app.infrastructure.database.repository import add, owned
from app.infrastructure.storage import pdf_path, write_pdf
from app.modules.parsing import mineru
from app.modules.project.model import Project
from app.modules.storage.model import FileObject
from app.modules.storage.repository import by_digest
from app.modules.storage.schema import PdfInput
from app.modules.storage.service import persist_file
from app.modules.user.service import lock_owner

from . import repository
from .extract import checked, extract
from .model import Manuscript, Material
from .results import selected


def view(row, detail=True):
    result = {
        "id": row.id,
        "project_id": row.project_id,
        "kind": row.kind,
        "created_at": row.created_at,
    }
    if isinstance(row, Material):
        result.update(
            name=row.name,
            revision=row.revision,
            group_id=row.group_id,
            has_file=bool(row.file_id),
            pending=bool(row.batch),
            ready=row.ready,
        )
        if detail:
            result["content"] = row.content
    else:
        result.update(
            title=row.title,
            custom_direction=row.custom_direction,
            research_plans=row.research_plans,
            requirements=row.requirements,
            language=row.language,
            citation_style=row.citation_style,
            lock_version=row.lock_version,
            materials=row.materials,
            papers=row.papers,
            research=[item["id"] for item in row.research],
            outline=row.outline,
        )
        if detail:
            result["blocks"] = row.doc_json
    return result


def usable(kind, content):
    if kind == "image":
        return True
    if kind == "table":
        return bool(content.get("mapping"))
    return bool(content.get("segments") or content.get("text"))


def listing(db, user, project_id, model):
    project = owned(db, user, Project, project_id)
    return [view(row, False) for row in repository.listing(db, project, model)]


def get(db, user, model, key):
    row = owned(db, user, model, key)
    result = view(row)
    if model is Manuscript:
        job = repository.writing(db, row)
        result.update(
            is_generating=bool(job and job.state in ("running", "queued")),
            job_id=job.id if job else None,
        )
    return result


def original(db, user, key):
    row = owned(db, user, Material, key)
    if not row.file_id:
        fail(404, "NO_FILE", "该材料没有上传原件")
    return row, pdf_path(owned(db, user, FileObject, row.file_id))


def create(db, user, project_id, name, text, upload, role="note"):
    project = owned(db, user, Project, project_id)
    if upload:
        data = upload.file.read(FILE_LIMIT + 1)
        if len(data) > FILE_LIMIT:
            fail(413, "FILE_TOO_LARGE", "单文件超过大小上限")
        name = (upload.filename or "").replace("\\", "/").split("/")[-1].strip()
        if not data or not name or len(name) > 255 or text.strip():
            fail(422, "INVALID_FILE", "请选择一个非空文件，文字请单独添加")
        digest = hashlib.sha256(data).hexdigest()
        kind, content = extract(name, data)
    else:
        if not name.strip() or not text.strip():
            fail(422, "REQUIRED", "请填写材料名称和内容")
        kind, content = "text", {"text": text.strip()}
    checked(len(json.dumps(content, ensure_ascii=False)) <= 3000000)
    content["role"] = role
    owner = lock_owner(db, user.id)
    file = None
    if upload:
        file = by_digest(db, owner, digest)
        if not file:
            if owner.used_bytes + len(data) > STORAGE_LIMIT:
                fail(413, "QUOTA_EXCEEDED", "剩余空间不足，请联系维护者")
            suffix = "pdf" if data.startswith(b"%PDF-") else "bin"
            file = FileObject(
                owner_id=user.id,
                digest=digest,
                size_bytes=len(data),
                storage_key=f"{user.id}/{new_id()}.{suffix}",
            )
            persist_file(db, owner, file)
            write_pdf(file, PdfInput(BytesIO(data), name))
    row = add(
        db,
        Material(
            project_id=project.id,
            owner_id=user.id,
            group_id=new_id(),
            revision=1,
            name=name.strip(),
            kind=kind,
            ready=usable(kind, content),
            content=content,
            file_id=file.id if file else None,
        ),
    )
    db.commit()
    return {**view(row), "used_bytes": owner.used_bytes}


def current(db, user, key, revision):
    lock_owner(db, user.id)
    row = owned(db, user, Material, key)
    if row.revision != revision or repository.latest(db, row) != revision:
        fail(409, "STALE_MATERIAL", "材料已更新，请刷新后重试")
    return row


def next_version(db, row, content, kind=None):
    content.setdefault("role", row.content.get("role", "note"))
    row.approval_id = None
    row.batch = None
    new = add(
        db,
        Material(
            owner_id=row.owner_id,
            project_id=row.project_id,
            group_id=row.group_id,
            name=row.name,
            kind=kind or row.kind,
            ready=usable(kind or row.kind, content),
            file_id=row.file_id,
            revision=row.revision + 1,
            content=content,
        ),
    )
    db.commit()
    return view(new)


def revise(db, user, key, data):
    row = current(db, user, key, data.revision)
    content = {**row.content, "text": data.text, "caption": data.caption}
    if data.role:
        content["role"] = data.role
    if row.kind == "table":
        rows = content["sheets"].get(data.sheet, [])
        i, j = data.header - 1, data.column - 1
        if (
            i >= len(rows) - 1
            or j >= len(rows[i])
            or not rows[i][j]
            or not data.metric
            or not data.unit
        ):
            fail(
                422,
                "INVALID_MAPPING",
                "请确认工作表、表头、指标列及单位，并至少保留一行数据",
            )
        content["mapping"] = data.model_dump(
            exclude={"revision", "caption", "text", "role"}
        )
    elif row.kind != "image" and not content.get("segments") and not data.text:
        fail(422, "REQUIRED", "请补录材料内容")
    return next_version(db, row, content)


def evidence(db, user, key):
    row = owned(db, user, Material, key)
    if not row.ready:
        fail(409, "NOT_READY", "请先确认表格或补录内容")
    content = row.content
    result = {
        **view(row, False),
        "role": content.get("role", "note"),
        "text": content.get("text", ""),
        "caption": content.get("caption", ""),
        "segments": content.get("segments", []),
    }
    if row.kind == "table":
        mapping = content["mapping"]
        rows = content["sheets"][mapping["sheet"]]
        j = mapping["column"] - 1
        result["mapping"] = mapping
        result["cells"] = [
            {
                "cell": f"{get_column_letter(j + 1)}{i}",
                "value": line[j] if j < len(line) else None,
            }
            for i, line in enumerate(rows, 1)
            if i > mapping["header"]
        ]
    return result


def save(db, user, data, project_id=None, key=None, version=None):
    lock_owner(db, user.id)
    if key:
        draft = owned(db, user, Manuscript, key)
        repository.editable(db, draft)
        if str(draft.lock_version) != version.strip('"'):
            fail(409, "STALE_DRAFT", "文稿已在其他窗口更新，请刷新后重试")
        project_id = draft.project_id
    project = owned(db, user, Project, project_id)
    values = data.model_dump(mode="json")
    if key and "research_plans" not in data.model_fields_set:
        values["research_plans"] = draft.research_plans
    else:
        values["research_plans"] = {
            mode: {k: v for k, v in plan.items() if v}
            for mode, plan in values["research_plans"].items()
            if any(plan.values())
        }
    if (
        key
        and draft.doc_json
        and (
            draft.kind != data.kind or draft.research_plans != values["research_plans"]
        )
    ):
        fail(409, "HAS_BODY", "文稿已有正文，请新建文稿更换写作模式或研究方案")
    values["research"] = selected(db, user, project.id, values["research"])
    if values["custom_direction"] and any(
        r["role"] == "direction" for r in values["research"]
    ):
        fail(422, "MULTIPLE_DIRECTIONS", "自定义方向与已有方向只能选择一个")
    papers = values["papers"]
    if key and draft.doc_json and papers != draft.papers:
        fail(
            409, "HAS_BODY", "已有正文，请在章节编辑器内添加引用，避免更改原有论文编号"
        )
    archived = set()
    if key and draft.doc_json:
        from .editor import catalog, detached

        archived = set(detached(db, draft)).intersection(papers, catalog(db, draft))
    if set(papers) - archived != repository.linked(db, project, papers) or len(
        set(papers)
    ) != len(papers):
        fail(422, "INVALID_PAPER", "请选择当前课题关联的论文")
    groups = set()
    for material_id in values["materials"]:
        item = owned(db, user, Material, material_id)
        if item.project_id != project.id or not item.ready or item.group_id in groups:
            fail(422, "INVALID_MATERIAL", "每份材料只能选择当前课题下一个已确认的版本")
        groups.add(item.group_id)
    if key:
        if draft.outline and any(
            getattr(draft, k) != v for k, v in values.items() if k != "citation_style"
        ):
            draft.outline = dict(draft.outline, confirmed=False, stale=True)
        for field, value in values.items():
            setattr(draft, field, value)
        draft.lock_version += 1
        if draft.doc_json:
            job = repository.writing(db, draft, True)
            if job and job.research["version"] == draft.lock_version - 1:
                job.research = dict(job.research, version=draft.lock_version)
    else:
        draft = add(db, Manuscript(owner_id=user.id, project_id=project.id, **values))
    db.commit()
    return view(draft)


def approve(db, user, key, data):
    row = current(db, user, key, data.revision)
    if row.kind != "scan" or row.batch:
        fail(409, "NOT_SCAN", "仅未处理的扫描版 PDF 可授权")
    row.approval_id = new_id()
    db.commit()
    return {"approval_id": row.approval_id, "revision": row.revision}


def parse(db, user, key, data):
    row = current(db, user, key, data.revision)
    if data.mode == "local":
        if not row.file_id or row.batch:
            fail(409, "NOT_AVAILABLE", "没有可重新读取的原件")
        _, path = original(db, user, key)
        kind, content = extract(row.name, path.read_bytes())
        checked(len(json.dumps(content, ensure_ascii=False)) <= 3000000)
        return next_version(db, row, content, kind)
    if (
        row.kind != "scan"
        or not row.approval_id
        or str(data.approval_id) != row.approval_id
    ):
        fail(409, "CONFIRMATION_REQUIRED", "请单独确认向 MinerU 发送本版完整扫描材料")
    file = owned(db, user, FileObject, row.file_id)
    content = pdf_path(file).read_bytes()
    if hashlib.sha256(content).hexdigest() != file.digest:
        fail(409, "FILE_CHANGED", "原件内容已变更")
    # 上传前先消费授权并持久化批次。轮询只查询状态，不重新上传。
    try:
        batch, url = mineru.prepare()
    except Exception:  # noqa: BLE001  屏蔽外部服务凭据
        fail(502, "MINERU_FAILED", "无法准备解析，请检查 MinerU 配置")
    row.sent_approval_id = row.approval_id
    row.approval_id = None
    row.batch = batch
    db.commit()
    try:
        mineru.upload(url, content)
    except Exception:  # noqa: BLE001  签名地址不能返回前端
        fail(502, "UPLOAD_UNKNOWN", "上传结果未知，请查询进度或手动补录，不会自动重发")
    return view(row)


def poll(db, user, key):
    row = owned(db, user, Material, key)
    batch, version = row.batch, row.revision
    if not batch:
        fail(409, "NO_BATCH", "没有待查询的解析")
    db.commit()
    try:
        result = mineru.poll(batch)
    except Exception:  # noqa: BLE001  屏蔽供应商响应
        fail(502, "POLL_FAILED", "未取得解析结果，请稍后查询或手动补录")
    db.expire_all()
    row = current(db, user, key, version)
    if row.batch != batch:
        fail(409, "STALE_MATERIAL", "材料已更新")
    if not result or result == "waiting-file":
        return view(row)
    segments = [{"page": item["page_no"], "text": item["text"]} for item in result]
    checked(sum(len(s["text"]) for s in segments) <= 3000000)
    return next_version(db, row, {"segments": segments, "method": "mineru"}, "document")
