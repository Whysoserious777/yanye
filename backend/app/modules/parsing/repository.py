import sqlalchemy as sa

from app.infrastructure.database.base import now
from app.infrastructure.database.repository import add
from app.modules.paper.model import PaperVersion
from app.modules.reading.model import ShortOperation
from app.modules.task.model import Job, Step

from .model import Consent, Paragraph, Run, Waiter


def preference(db, owner):
    return db.get(Consent, owner)


def find(db, version, lock=False):
    if lock:
        db.refresh(version, with_for_update=True)
    stmt = sa.select(Run).where(Run.version_id == version.id)
    return db.scalar(stmt.with_for_update() if lock else stmt)


def previous(db, owner, key):
    return db.scalar(
        sa.select(Job).where(Job.owner_id == owner, Job.idempotency_key == str(key))
    )


def waiters(db, run):
    return db.execute(
        sa.select(Job, Waiter)
        .join(Waiter, Job.id == Waiter.job_id)
        .where(Waiter.parse_id == run.id, Job.state.in_(["queued", "running"]))
        .order_by(Job.created_at)
        .with_for_update()
    ).all()


def waiting_operations(db, run):
    """等待本次解析的短操作；与任务步骤共用同一解析批次。"""
    return db.scalars(
        sa.select(ShortOperation)
        .where(
            ShortOperation.parse_id == run.id,
            ShortOperation.state == "waiting_parse",
        )
        .with_for_update()
    ).all()


def progress(db, job, n, state, error=None):
    # 向量化的第一步涵盖完整解析，成功后交回索引队列。
    if job.kind == "index":
        n, state = (1, "queued") if state == "succeeded" else (0, state)
    job.completed = n
    job.state = state
    job.attempt = 1
    job.error_code = error
    job.unread = state in ("failed", "succeeded")
    db.execute(
        sa.update(Step)
        .where(Step.job_id == job.id)
        .values(
            state=sa.case(
                (Step.step_key < n, "succeeded"),
                (Step.step_key == n, state),
                else_="pending",
            ),
            error_code=sa.case((Step.step_key == n, error), else_=None),
        )
    )


def due(db):
    return db.scalar(
        sa.select(Run)
        .where(
            Run.state.in_(["queued", "uploading", "polling"]), Run.next_poll_at <= now()
        )
        .order_by(Run.next_poll_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )


def results(db, run, page):
    return page.fetch(
        db,
        sa.select(Paragraph)
        .where(Paragraph.parse_id == run.id)
        .order_by(Paragraph.ordinal),
        lambda p: {
            "ordinal": p.ordinal,
            "page_no": p.page_no,
            "section_path": p.section_path,
            "bbox": p.bbox,
            "text": p.text,
        },
    )


def link(db, job, run, grant):
    add(db, Waiter(job_id=job.id, parse_id=run.id, grant_id=grant))


def version(db, run):
    return db.get(PaperVersion, run.version_id)
