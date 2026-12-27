from sqlalchemy import select

from app.modules.paper.model import CurrentVersion, Paper, PaperSource, PaperVersion
from app.modules.project.model import ProjectPaper
from app.modules.storage.model import FileObject
from app.modules.storage.schema import version_view


def batch_details(db, ids):
    records = db.execute(
        select(PaperVersion, FileObject.size_bytes)
        .join(CurrentVersion, CurrentVersion.version_id == PaperVersion.id)
        .join(FileObject, FileObject.id == PaperVersion.file_id)
        .where(CurrentVersion.paper_id.in_(ids))
    )
    versions = {v.paper_id: (v, size) for v, size in records}
    links = {key: [] for key in ids}
    for pid, project in db.execute(
        select(ProjectPaper.paper_id, ProjectPaper.project_id).where(
            ProjectPaper.paper_id.in_(ids)
        )
    ):
        links[pid].append(project)
    return versions, links


def list_papers(db, user, page, project=None):
    stmt = (
        select(Paper)
        .where(Paper.owner_id == user.id)
        .order_by(Paper.updated_at.desc(), Paper.id)
    )
    if project:
        stmt = stmt.join(ProjectPaper, ProjectPaper.paper_id == Paper.id).where(
            ProjectPaper.project_id == project.id
        )
    return page.fetch(db, stmt, lambda paper: paper)


def versions(db, paper, page):
    stmt = (
        select(PaperVersion, FileObject.size_bytes)
        .join(FileObject, FileObject.id == PaperVersion.file_id)
        .where(PaperVersion.paper_id == paper.id)
        .order_by(PaperVersion.version_no.desc())
    )
    return page.fetch(db, stmt, version_view)


def identify(db, user, meta):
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
    return doi_paper, source, source_paper


def first_by_file(db, user, file):
    return db.scalar(
        select(Paper)
        .join(PaperVersion, PaperVersion.paper_id == Paper.id)
        .where(Paper.owner_id == user.id, PaperVersion.file_id == file.id)
        .order_by(Paper.created_at)
    )


def has_file(db, paper, file):
    return db.scalar(
        select(PaperVersion.id).where(
            PaperVersion.paper_id == paper.id, PaperVersion.file_id == file.id
        )
    )


def current(db, paper):
    return db.get(CurrentVersion, paper.id)


def version_number(db, previous):
    return db.get(PaperVersion, previous.version_id).version_no
