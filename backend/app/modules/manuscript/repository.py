from sqlalchemy import func, select
from sqlalchemy.orm import defer

from app.core.exceptions import fail
from app.infrastructure.database.base import now
from app.modules.project.model import ProjectPaper
from app.modules.task.model import Job

from .model import Discussion, Manuscript, Material, Revision


def writing(db, draft, lock=False):
    stmt = (
        select(Job)
        .where(
            Job.kind == "write",
            Job.owner_id == draft.owner_id,
            Job.project_id == draft.project_id,
            Job.research["draft"].as_string() == draft.id,
        )
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return db.scalar(stmt)


def editable(db, draft):
    if db.scalar(
        select(Revision.id)
        .where(
            Revision.manuscript_id == draft.id,
            Revision.owner_id == draft.owner_id,
            Revision.lease_until > now(),
        )
        .limit(1)
    ):
        fail(409, "MANUSCRIPT_GENERATING", "正在生成单章预览，请稍后再编辑")
    job = writing(db, draft, True)
    if job and job.state in ("running", "queued"):
        fail(409, "MANUSCRIPT_GENERATING", "正文生成中，请等待完成或取消任务")


def recover_writing(db):
    from app.modules.task.repository import mark_step

    for job in db.scalars(
        select(Job)
        .where(
            Job.kind == "write",
            Job.state.in_(("queued", "running")),
            Job.lease_until <= now(),
        )
        .with_for_update(skip_locked=True)
    ):
        job.error_code = "QUEUE_INTERRUPTED" if job.state == "queued" else "INTERRUPTED"
        job.state = "failed"
        job.lease_until = None
        job.unread = True
        mark_step(db, job, "failed", job.error_code)


def discussions(db, draft):
    return db.scalars(
        select(Discussion)
        .where(
            Discussion.owner_id == draft.owner_id, Discussion.manuscript_id == draft.id
        )
        .options(defer(Discussion.turns))
        .order_by(Discussion.created_at.desc())
    ).all()


def listing(db, project, model):
    stmt = select(model).where(
        model.owner_id == project.owner_id, model.project_id == project.id
    )
    if model is Manuscript:
        stmt = stmt.options(defer(Manuscript.doc_json))
    else:
        stmt = stmt.options(defer(Material.content))
    return db.scalars(stmt.order_by(model.created_at.desc())).all()


def latest(db, row):
    return db.scalar(
        select(func.max(Material.revision)).where(Material.group_id == row.group_id)
    )


def linked(db, project, ids):
    return set(
        db.scalars(
            select(ProjectPaper.paper_id).where(
                ProjectPaper.owner_id == project.owner_id,
                ProjectPaper.project_id == project.id,
                ProjectPaper.paper_id.in_(ids),
            )
        )
    )
