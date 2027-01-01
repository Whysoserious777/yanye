from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.exceptions import fail
from app.infrastructure.database.base import now
from app.infrastructure.database.repository import add, owned
from app.infrastructure.storage import write_pdf
from app.modules.paper.model import CurrentVersion, Paper, PaperSource, PaperVersion
from app.modules.storage import service as storage
from app.modules.user.model import Account
from app.modules.user.service import lock_owner

from . import repository
from .schema import Metadata, paper_fields


def require_paper(db, user, paper_id):
    return owned(db, user, Paper, paper_id)


def has_current(db, paper):
    return repository.current(db, paper) is not None


def store_download(db, user, paper, upload):
    file, is_new = storage.locate_file(db, user, upload)
    paper = require_paper(db, user, paper.id)
    if has_current(db, paper):
        return False
    save_version(db, user, paper, file, is_new, upload)
    db.commit()
    return True


def save_source(db, user, meta, hit):
    # 题录和公开链接共用一次事务，下载失败时仍可重试。
    paper = create_record(user, db, meta, None)
    paper.links = list(dict.fromkeys([*(paper.links or []), *hit.links]))
    paper.abstract = hit.abstract or paper.abstract
    paper.open_pdf_url = hit.open_pdf_url or paper.open_pdf_url
    db.commit()
    return paper


def paper_view(db, paper):
    return batch_view(db, [paper])[0]


def batch_view(db, papers):
    # 当页批量加载版本及所属课题，避免跨机器逐行查询。
    if not papers:
        return []
    ids = [paper.id for paper in papers]
    versions, links = repository.batch_details(db, ids)
    return [
        paper_fields(paper, *versions.get(paper.id, (None, 0, None)), links[paper.id])
        for paper in papers
    ]


def list_papers(db, user, page, project=None):
    result = repository.list_papers(db, user, page, project)
    result["items"] = batch_view(db, result["items"])
    return result


def papers(user: Account, db: Session, page):
    return list_papers(db, user, page)


def paper_detail(paper_id: UUID, user: Account, db: Session):
    return paper_view(db, owned(db, user, Paper, paper_id))


def read_file(version_id, user, db):
    version = owned(db, user, PaperVersion, version_id)
    return storage.file_path(db, user, version.file_id)


def identify(db, user, meta):
    if bool(meta.source) != bool(meta.source_id):
        fail(422, "INVALID_SOURCE", "来源和来源编号需同时提供")
    doi_paper, source, source_paper = repository.identify(db, user, meta)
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
        add(
            db,
            PaperSource(
                owner_id=user.id,
                paper_id=paper.id,
                source=meta.source,
                source_id=meta.source_id,
            ),
        )
    if meta.doi and not paper.doi:
        paper.doi = meta.doi


def save_version(db, user, paper, file, is_new, upload):
    if has_current(db, paper):
        if not is_new and repository.has_file(db, paper, file):
            return
        fail(409, "FULL_TEXT_EXISTS", "该论文已有全文，不能重复补传")
    if is_new:
        storage.persist_file(db, user, file)
    filename = Path((upload.filename or "paper.pdf").replace("\\", "/")).name[:255]
    version = PaperVersion(
        owner_id=user.id,
        paper_id=paper.id,
        file_id=file.id,
        version_no=1,
        filename=filename,
    )
    add(db, version)
    add(db, CurrentVersion(owner_id=user.id, paper_id=paper.id, version_id=version.id))
    paper.updated_at = now()
    db.flush()
    if is_new:
        write_pdf(file, upload)


def add_paper(user, db, data):
    paper = create_record(user, db, *data)
    db.commit()
    return paper_view(db, paper)


def fill_missing(paper, meta):
    for field in ("authors", "year", "venue", "abstract"):
        if not getattr(paper, field) and getattr(meta, field):
            setattr(paper, field, getattr(meta, field))


def create_record(user, db, meta, upload):
    file, is_new = storage.locate_file(db, user, upload)
    paper, source = identify(db, user, meta)
    # 直接上传已有文件时复用对应论文；不同的明确题录标识不以题名自动合并。
    if not paper and file and not is_new and not meta.doi and not meta.source:
        paper = repository.first_by_file(db, user, file)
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
            venue=meta.venue,
            abstract=meta.abstract,
            doi=meta.doi,
            year=meta.year,
        )
        add(db, paper)
    attach_source(db, user, paper, meta, source)
    if file:
        fill_missing(paper, meta)
        save_version(db, user, paper, file, is_new, upload)
    return paper


def edit_paper(paper_id: UUID, meta: Metadata, user: Account, db: Session):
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


def add_version(paper_id: UUID, user: Account, db: Session, data):
    meta, upload = data
    if not upload:
        fail(422, "FILE_REQUIRED", "请上传文件")
    lock_owner(db, user.id)
    paper = owned(db, user, Paper, paper_id)
    if has_current(db, paper):
        fail(409, "FULL_TEXT_EXISTS", "该论文已有全文，不能重复补传")
    file, is_new = storage.locate_file(db, user, upload)
    fill_missing(paper, meta)
    if not paper.doi and meta.doi:
        found, _ = identify(db, user, Metadata(doi=meta.doi))
        if found and found.id != paper.id:
            fail(409, "IDENTITY_CONFLICT", "该 DOI 已被其他论文使用，请核对后再补传")
        paper.doi = meta.doi
    save_version(db, user, paper, file, is_new, upload)
    db.commit()
    return paper_view(db, paper)


def delete_paper(paper_id, user, db):
    owner = lock_owner(db, user.id)
    paper = owned(db, owner, Paper, paper_id)
    from app.modules.manuscript.editor import archive_paper

    archive_paper(db, paper)
    files = repository.remove_paper(db, paper)
    keys = storage.release_unused(db, owner, files)
    db.commit()
    return {"cleanup_pending": bool(keys) and not storage.cleanup(db, keys)}
