from sqlalchemy import delete, select

from app.modules.knowledge.model import schedule_removal
from app.modules.paper.model import CurrentVersion, Paper, PaperSource, PaperVersion
from app.modules.parsing.model import Paragraph, Run, Waiter
from app.modules.project.model import ProjectPaper
from app.modules.reading.model import Evidence, ShortOperation
from app.modules.storage.model import FileObject
from app.modules.task.model import Job, Step
from app.modules.translation.model import Segment, Translation


def batch_details(db, ids):
    records = db.execute(
        select(PaperVersion, FileObject.size_bytes, Run.state)
        .outerjoin(Run, Run.version_id == PaperVersion.id)
        .join(CurrentVersion, CurrentVersion.version_id == PaperVersion.id)
        .join(FileObject, FileObject.id == PaperVersion.file_id)
        .where(CurrentVersion.paper_id.in_(ids))
    )
    versions = {v.paper_id: (v, size, state) for v, size, state in records}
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


def remove_paper(db, paper):
    # 先锁解析记录，再锁相关任务，和解析 Worker 的加锁顺序一致。
    versions = select(PaperVersion.id).where(PaperVersion.paper_id == paper.id)
    runs = db.scalars(
        select(Run.id).where(Run.version_id.in_(versions)).with_for_update()
    ).all()
    # 总结与选段问答不属于任务，需按版本单独清理证据与短操作。
    db.execute(
        delete(Evidence).where(
            Evidence.owner_id == paper.owner_id, Evidence.version_id.in_(versions)
        )
    )
    db.execute(
        delete(ShortOperation).where(
            ShortOperation.owner_id == paper.owner_id,
            ShortOperation.version_id.in_(versions),
        )
    )
    if runs:
        jobs = db.execute(
            select(Job.id, Job.kind, Job.state)
            .join(Waiter, Waiter.job_id == Job.id)
            .where(
                Waiter.parse_id.in_(runs),
                Job.owner_id == paper.owner_id,
                Job.kind.in_(("parse", "index", "research_parse")),
            )
            .with_for_update()
        ).all()
        for jid, kind, state in jobs:
            if kind == "index" and state != "cancelled":
                schedule_removal(db, jid, state == "running")
        jobs = [jid for jid, _, _ in jobs]
        translated = db.scalars(
            select(Job.id)
            .join(Translation)
            .where(Translation.parse_id.in_(runs), Job.owner_id == paper.owner_id)
            .with_for_update()
        ).all()
        db.execute(delete(Segment).where(Segment.parse_id.in_(runs)))
        db.execute(delete(Translation).where(Translation.job_id.in_(translated)))
        jobs = [*jobs, *translated]
        db.execute(delete(Paragraph).where(Paragraph.parse_id.in_(runs)))
        db.execute(delete(Waiter).where(Waiter.job_id.in_(jobs)))
        db.execute(delete(Step).where(Step.job_id.in_(jobs)))
        db.execute(delete(Job).where(Job.id.in_(jobs)))
        db.execute(delete(Run).where(Run.id.in_(runs)))

    files = db.scalars(
        select(PaperVersion.file_id).where(PaperVersion.paper_id == paper.id)
    ).all()
    for model in (ProjectPaper, PaperSource, CurrentVersion, PaperVersion):
        db.execute(delete(model).where(model.paper_id == paper.id))
    db.delete(paper)
    db.flush()
    return files
