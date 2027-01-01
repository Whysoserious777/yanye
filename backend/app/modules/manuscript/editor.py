"""正文编辑、快照与导出。正文内部编号按章绑定文献，显示编号由全文顺序确定。"""

import re
from types import SimpleNamespace
from typing import Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import defer

from app.core.exceptions import fail
from app.infrastructure.database.repository import add, owned
from app.modules.paper.model import Paper
from app.modules.project.model import ProjectPaper
from app.modules.task.model import Step
from app.modules.user.service import lock_owner

from . import chapter_flow, chat_sources, export, lexical, outline, repository, service
from .citations import Citation
from .model import Manuscript, Material, Revision
from .schema import Input

MARK = re.compile(r"\[([0-9]{1,8})\]")


class Node(Input):
    kind: Literal["paragraph", "h2", "h3", "table", "formula", "figure"]
    text: str = Field(default="", max_length=100000, pattern=r"^[^\x00]*$")
    material: UUID | None = None
    rows: list[list[str]] = Field(default_factory=list, max_length=100)


class Edit(Input):
    title: str = Field(min_length=1, max_length=150, pattern=r"^[^\x00\r\n]+$")
    nodes: list[Node] = Field(min_length=1, max_length=500)
    sources: list[UUID] = Field(max_length=500)


class Named(Input):
    name: str = Field(min_length=1, max_length=100, pattern=r"^[^\x00]+$")


class Confirm(Input):
    confirmed: Literal[True]


class Suggest(Input):
    sentence: str = Field(min_length=2, max_length=1000)
    scope: Literal["project", "library"] = "project"


class Download(Input):
    format: Literal["docx", "pdf", "md", "latex"]
    revision_id: UUID | None = None
    style: Literal["ieee", "gbt7714"] | None = None


def manuscript(db, user, key):
    return owned(db, user, Manuscript, key)


def figures(db, draft):
    return db.scalars(
        select(Material).where(
            Material.owner_id == draft.owner_id,
            Material.project_id == draft.project_id,
            Material.kind == "image",
        )
    ).all()


def archive_paper(db, paper):
    # 删除前保留题录，不复制原文或向量。调用方已锁定账号。
    for draft in db.scalars(
        select(Manuscript).where(Manuscript.owner_id == paper.owner_id)
    ):
        if paper.id not in draft.papers and not any(
            paper.id in b.get("sources", []) for b in draft.doc_json
        ):
            continue
        repository.editable(db, draft)
        job = repository.writing(db, draft)
        if (
            paper.id in draft.papers
            and job
            and job.state == "waiting"
            and job.completed < job.research["total"]
        ):
            fail(
                409,
                "PAPER_IN_USE",
                f"《{draft.title}》仍需这篇论文，请先完成写作或取消任务",
            )
        draft.archived_refs = {
            **draft.archived_refs,
            paper.id: {
                "title": paper.title,
                "author": paper.authors,
                "year": paper.year,
                "journal": paper.venue,
                "doi": paper.doi,
            },
        }
        if job and job.research["version"] == draft.lock_version:
            job.research = dict(job.research, version=draft.lock_version + 1)
        draft.lock_version += 1


def source_ids(draft):
    ids = set(draft.papers)
    for b in draft.doc_json:
        ids.update(b.get("sources", []))
    return ids


def catalog(db, draft):
    ids = source_ids(draft)
    refs = {k: v for k, v in draft.archived_refs.items() if k in ids}
    refs.update(
        {
            p.id: {
                "title": p.title,
                "author": p.authors,
                "year": p.year,
                "journal": p.venue,
            }
            for p in db.scalars(
                select(Paper).where(Paper.owner_id == draft.owner_id, Paper.id.in_(ids))
            )
        }
    )
    missing = ids - refs.keys()
    if missing:
        for content in db.scalars(
            select(Revision.content)
            .where(
                Revision.owner_id == draft.owner_id,
                Revision.manuscript_id == draft.id,
                Revision.kind.in_(["named", "backup"]),
            )
            .order_by(Revision.created_at.desc())
        ):
            for key in list(missing):
                if ref := content.get("references", {}).get(key):
                    refs[key] = ref
                    missing.remove(key)
            if not missing:
                break
    return refs


def detached(db, draft):
    ids = source_ids(draft)
    return sorted(
        ids
        - set(
            db.scalars(
                select(Paper.id).where(
                    Paper.owner_id == draft.owner_id, Paper.id.in_(ids)
                )
            )
        )
    )


class Bibliography(Input):
    author: str = Field(min_length=1, max_length=2000)
    title: str = Field(min_length=1, max_length=1000)
    year: int = Field(ge=1, le=9999)
    journal: str = Field(default="", max_length=500)


def repair(db, user, key, version, paper_id, data):
    lock_owner(db, user.id)
    draft = outline.current(db, user, key, version)
    if str(paper_id) not in detached(db, draft):
        fail(422, "INVALID_SOURCE", "仅可补录本稿中已失去原文的题录")
    draft.archived_refs = {**draft.archived_refs, str(paper_id): data.model_dump()}
    return commit_metadata(db, draft)


def commit_metadata(db, draft):
    # 修改题录或摘要不应重置正文检查点。
    job = repository.writing(db, draft, True)
    if job and job.research["version"] == draft.lock_version:
        job.research = dict(job.research, version=draft.lock_version + 1)
    draft.lock_version += 1
    db.commit()
    return {"version": draft.lock_version}


def snapshot(db, draft):
    return {
        "title": draft.title,
        "language": draft.language,
        "style": draft.citation_style,
        "papers": draft.papers,
        "blocks": draft.doc_json,
        "references": catalog(db, draft),
        "front_matter": draft.front_matter,
    }


def chapter(draft, index):
    if not 1 <= index <= len(draft.doc_json):
        fail(404, "NO_CHAPTER", "章节不存在")
    return draft.doc_json[index - 1]


def validate_nodes(db, user, draft, data):
    sources = list(map(str, data.sources))
    new_ids = set(sources) - source_ids(draft)
    if (
        len(set(sources)) != len(sources)
        or len(new_ids)
        != db.query(Paper)
        .filter(Paper.owner_id == user.id, Paper.id.in_(new_ids))
        .count()
    ):
        fail(422, "INVALID_SOURCE", "请核对引用来源")
    if len(data.model_dump_json()) > 350000:
        fail(422, "TOO_LONG", "章节过长")
    parts = []
    try:
        for n in data.nodes:
            if n.kind == "table":
                if (
                    not n.rows
                    or not 1 <= len(n.rows[0]) <= 12
                    or any(
                        len(r) != len(n.rows[0])
                        or any(len(c) > 500 or "\x00" in c for c in r)
                        for r in n.rows
                    )
                ):
                    raise ValueError("表格需有 1 至 12 列且列数一致，每格最多 500 字")
                parts.extend(" | ".join(r) for r in n.rows)
                continue
            if not n.text:
                raise ValueError("请填写正文、标题或插图说明")
            if n.kind == "figure" and (
                not n.material
                or str(n.material) not in {f.id for f in figures(db, draft)}
            ):
                raise ValueError("请使用当前课题中的图片材料")
            if n.kind == "formula":
                export.formula(n.text)
            if n.kind == "paragraph" and any(
                not 1 <= int(i) <= len(sources) for i in MARK.findall(n.text)
            ):
                raise ValueError("引用编号无对应文献，请通过引用工具插入")
            parts.append(n.text)
        text = "\n\n".join(parts)
        if not text.strip() or len(text) > 100000:
            raise ValueError("章节需有内容且不超过十万字")
    except ValueError as exc:
        fail(422, "INVALID_BLOCK", str(exc))
    return dict(data.model_dump(mode="json"), text=text)


def commit_body(db, draft, blocks):
    job = repository.writing(db, draft, True)
    draft.doc_json = blocks
    draft.lock_version += 1
    if job:
        job.research = dict(job.research, version=draft.lock_version, partial=None)
        if len(blocks) != job.completed:
            job.state = (
                "waiting" if len(blocks) < job.research["total"] else "succeeded"
            )
            job.wait_reason = "paused" if job.state == "waiting" else None
            job.error_code = None
            job.cancel_reason = None
            for step in db.scalars(select(Step).where(Step.job_id == job.id)):
                done = step.step_key < len(blocks)
                step.state = "succeeded" if done else "pending"
                step.output_ref = f"chapter/{step.step_key + 1}" if done else None
                step.error_code = None
        job.completed = len(blocks)
    db.commit()
    return {"version": draft.lock_version}


def edit(db, user, key, version, index, data):
    lock_owner(db, user.id)
    draft = outline.current(db, user, key, version)
    old = chapter(draft, index)
    changes = validate_nodes(db, user, draft, data)
    blocks = list(draft.doc_json)
    blocks[index - 1] = dict(
        old,
        **changes,
        edited=True,
        summary="",
        edit_excerpt=chapter_flow.edit_excerpt(old["text"], changes["text"]),
    )
    return commit_body(db, draft, blocks)


def record(db, draft, name, kind, content=None):
    return add(
        db,
        Revision(
            owner_id=draft.owner_id,
            manuscript_id=draft.id,
            version=draft.lock_version,
            name=name,
            kind=kind,
            content=snapshot(db, draft) if content is None else content,
        ),
    )


def info(row):
    return {
        "id": row.id,
        "name": row.name,
        "kind": row.kind,
        "version": row.version,
        "created_at": row.created_at,
    }


def backup(db, draft, name):
    try:
        record(db, draft, name, "backup")
    except SQLAlchemyError:
        db.rollback()
        fail(503, "BACKUP_FAILED", "备份失败，当前文稿未替换，请稍后重试")


def history(db, user, key):
    draft = owned(db, user, Manuscript, key)
    return [
        info(r)
        for r in db.scalars(
            select(Revision)
            .where(
                Revision.owner_id == user.id,
                Revision.manuscript_id == draft.id,
                Revision.kind.in_(["named", "backup", "preview"]),
            )
            .options(defer(Revision.content))
            .order_by(Revision.created_at.desc())
        )
    ]


def save(db, user, key, version, data):
    lock_owner(db, user.id)
    draft = outline.current(db, user, key, version)
    chapter(draft, 1)
    row = record(db, draft, data.name, "named")
    db.commit()
    return info(row)


def revision(db, user, draft, rid):
    row = owned(db, user, Revision, rid)
    if row.manuscript_id != draft.id or row.kind not in ("backup", "named", "preview"):
        fail(404, "NOT_FOUND", "未找到该版本")
    return row


def restore(db, user, rid, version):
    lock_owner(db, user.id)
    row = owned(db, user, Revision, rid)
    draft = outline.current(db, user, row.manuscript_id, version)
    if row.kind not in ("backup", "named"):
        fail(409, "NOT_VERSION", "候选稿请从重写预览应用")
    content = row.content
    if content["papers"] != draft.papers:
        fail(409, "STALE_DRAFT", "引用来源已变化")
    backup(db, draft, "恢复前 · " + draft.title[:80])
    draft.front_matter = content.get("front_matter", {})
    draft.archived_refs = {**draft.archived_refs, **content.get("references", {})}
    draft.title = content["title"]
    draft.citation_style = content["style"]
    draft.language = content["language"]
    return commit_body(db, draft, content["blocks"])


def suggest(db, user, key, data):
    draft = owned(db, user, Manuscript, key)
    stmt = select(Paper.id).where(Paper.owner_id == user.id)
    if data.scope == "project":
        stmt = stmt.join(ProjectPaper, ProjectPaper.paper_id == Paper.id).where(
            ProjectPaper.project_id == draft.project_id,
            ProjectPaper.owner_id == user.id,
        )
    ids = list(db.scalars(stmt.order_by(Paper.id)))
    terms = set(lexical.tokens(data.sentence))
    items = []
    for start in range(0, len(ids), 200):
        papers = ids[start : start + 200]
        _, hits = chat_sources.passages(
            db, SimpleNamespace(owner_id=user.id, papers=papers), data.sentence, None
        )
        for hit in hits:
            score = len(terms.intersection(lexical.tokens(hit["text"])))
            if score:
                items.append(dict(hit, id=papers[hit["paper"] - 1], score=score))
    return {
        "scope": data.scope,
        "count": len(ids),
        "items": sorted(items, key=lambda h: -h["score"])[:8],
    }


def render(db, user, draft, data):
    if data.revision_id:
        row = revision(db, user, draft, data.revision_id)
        if row.kind == "preview":
            fail(422, "NOT_VERSION", "请先应用候选稿")
        doc = row.content
    else:
        doc = snapshot(db, draft)
    blocks = []
    assets = {}
    try:
        for b in doc["blocks"]:
            blocks.append(("heading", 1, b["title"]))
            sources = b.get("sources", doc["papers"])
            for n in b.get("nodes", [{"kind": "paragraph", "text": b["text"]}]):
                k, t = n["kind"], n["text"]
                if k == "paragraph":
                    parts = MARK.split(t)
                    for i in range(1, len(parts), 2):
                        index = int(parts[i])
                        if not 1 <= index <= len(sources):
                            raise ValueError("文中有未绑定的引用编号")
                        parts[i] = Citation(
                            f"{len(blocks)}-{i}", sources[index - 1], ""
                        )
                    blocks.append((k, *parts))
                elif k == "figure":
                    m, path = service.original(db, user, n["material"])
                    if m.project_id != draft.project_id or m.kind != "image":
                        raise ValueError("请核对图片来源")
                    if m.id not in assets:
                        assets[m.id] = path.read_bytes()
                    blocks.append((k, m.id, t))
                elif k == "table":
                    blocks.append((k, n["rows"], None))
                elif k == "formula":
                    blocks.append((k, t))
                else:
                    blocks.append(("heading", int(k[1]), t))
        if not blocks:
            raise ValueError("请先完成正文")
        return export.export_manuscript(
            dict(
                doc, abstracts=doc.get("front_matter", {}), blocks=blocks, assets=assets
            ),
            data.format,
            data.style or doc["style"],
        )
    except (OSError, ValueError) as exc:
        fail(
            422,
            "EXPORT_ERROR",
            str(exc) if isinstance(exc, ValueError) else "请核对插图文件",
        )
