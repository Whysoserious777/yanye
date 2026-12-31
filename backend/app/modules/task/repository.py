import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.infrastructure.database.base import now

from .model import Job, Step


def insert(db, job):
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
            db.add_all(
                Step(job_id=job.id, step_key=i, state="pending") for i in range(3)
            )
        return job
    except IntegrityError:
        # 唯一约束冲突只回滚本次保存点，外层事务由服务控制。
        old = db.scalar(
            sa.select(Job).where(
                Job.owner_id == job.owner_id, Job.idempotency_key == job.idempotency_key
            )
        )
        if old is None:
            raise
        return old


def listing(db, owner, page, format_job):
    scope = (Job.owner_id == owner) & Job.kind.notin_(["excerpt", "research_parse"])
    result = page.fetch(
        db,
        sa.select(Job)
        .options(selectinload(Job.translation))
        .where(scope)
        .order_by(Job.created_at.desc(), Job.id.desc()),
        format_job,
    )
    result["unread_count"] = db.scalar(
        sa.select(sa.func.count()).select_from(Job).where(scope, Job.unread)
    )
    return result


def refresh(db, job):
    db.refresh(job, with_for_update={"read": True})


def steps(db, job):
    return db.scalars(
        sa.select(Step).where(Step.job_id == job.id).order_by(Step.step_key)
    ).all()


def change(db, job, *checks, **values):
    # 读取后状态或尝试号变化时，不允许过期操作覆盖新状态。
    return (
        db.execute(
            sa.update(Job)
            .where(
                Job.id == job.id,
                Job.state == job.state,
                Job.attempt == job.attempt,
                Job.completed == job.completed,
                *checks,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        ).rowcount
        == 1
    )


def mark_step(db, job, state, error=None, output=None):
    db.execute(
        sa.update(Step)
        .where(Step.job_id == job.id, Step.step_key == job.completed)
        .values(state=state, error_code=error, output_ref=output)
    )


def candidate(db, expired=False):
    match = (
        (Job.state == "running", Job.lease_until <= now())
        if expired
        else (Job.state == "queued", Job.next_run_at <= now())
    )
    return db.scalar(
        sa.select(Job)
        .where(Job.kind == "mock", *match)
        .order_by(Job.next_run_at, Job.created_at, Job.id)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
