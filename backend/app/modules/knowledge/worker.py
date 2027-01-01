import logging
from datetime import timedelta

import sqlalchemy as sa

from app.infrastructure.database.base import now
from app.infrastructure.database.session import Sessions
from app.modules.parsing.model import Paragraph, Run
from app.modules.task.model import Job
from app.modules.task.repository import mark_step
from app.modules.user.model import Account

from . import embedding, store
from . import repository as repo
from .chunks import SUPPORTED, chunks
from .model import Chunk, IndexRun, PendingRemoval


def fail(db, job, code):
    job.state = "failed"
    job.unread = True
    job.error_code = code
    job.lease_until = None
    mark_step(db, job, "failed", code)


def claim():
    with Sessions.begin() as db:
        # 仅领取时串行，网络操作均在事务外；解析中的任务不占向量名额。
        if db.get_bind().dialect.name == "postgresql":
            if not db.scalar(sa.text("SELECT pg_try_advisory_xact_lock(35001)")):
                return
        else:
            db.execute(sa.update(Job).where(sa.false()).values(attempt=0))
        active = sa.select(Job).where(Job.kind == "index", Job.completed >= 1)
        running = db.scalar(active.where(Job.state == "running").with_for_update())
        if running:
            if db.scalar(
                sa.select(Job.id).where(Job.id == running.id, Job.lease_until <= now())
            ):
                fail(db, running, "INDEX_INTERRUPTED")
            return
        job = db.scalar(
            active.where(Job.state == "queued")
            .order_by(Job.created_at, Job.id)
            .limit(1)
            .with_for_update()
        )
        if not job:
            return
        run = db.get(IndexRun, job.id)
        if run.model_digest != embedding.DIGEST or run.strategy not in SUPPORTED:
            fail(db, job, "MODEL_CHANGED")
            return
        if not run.total:
            rows = db.scalars(
                sa.select(Paragraph)
                .join(Run, Run.id == Paragraph.parse_id)
                .where(Run.version_id == run.version_id, Run.state == "ready")
                .order_by(Paragraph.ordinal)
            )
            parts = list(chunks(job.id, rows, run.strategy))
            if not parts:
                fail(db, job, "NO_TEXT")
                return
            db.add_all(parts)
            run.total = len(parts)
        job.state = "running"
        job.attempt += 1
        job.lease_until = now() + timedelta(minutes=4)
        mark_step(db, job, "running")
        return job.id, job.attempt


def current(db, jid, attempt):
    job = db.scalar(
        sa.select(Job)
        .where(
            Job.id == jid,
            Job.state == "running",
            Job.attempt == attempt,
            Job.lease_until > now(),
        )
        .with_for_update()
    )
    if job and db.get(Account, job.owner_id).status != "active":
        fail(db, job, "ACCOUNT_DISABLED")
        return None
    if job:
        job.lease_until = now() + timedelta(minutes=4)
    return job


def execute(jid, attempt):
    try:
        store.ensure()
        while True:
            with Sessions.begin() as db:
                job = current(db, jid, attempt)
                if not job:
                    return
                run = db.get(IndexRun, jid)
                verify = job.completed == 2
                offset = 0 if verify else run.written
                stmt = (
                    repo.fragments()
                    .where(Chunk.run_id == jid, Chunk.seq >= offset)
                    .order_by(Chunk.seq)
                    .limit(1 if verify else embedding.BATCH)
                )
                rows = [(c.seq, repo.original(c, p)) for c, p in db.execute(stmt)]
                if not rows:
                    raise ValueError("缺少原文")
                owner, version = job.owner_id, run.version_id
            vectors = embedding.embed([text for _, text in rows])
            with Sessions.begin() as db:
                if not current(db, jid, attempt):
                    return
            if verify:
                store.verify(owner, version, jid, run.total, vectors[0])
            else:
                store.write(owner, version, jid, rows, vectors)
            with Sessions.begin() as db:
                job = current(db, jid, attempt)
                if not job:
                    return
                if verify:
                    mark_step(db, job, "succeeded")
                    job.completed = 3
                    job.state = "succeeded"
                    job.lease_until = None
                    job.unread = True
                    return
                run = db.get(IndexRun, jid)
                run.written += len(rows)
                if run.written == run.total:
                    mark_step(db, job, "succeeded")
                    job.completed = 2
                    mark_step(db, job, "running")
    except Exception as exc:  # noqa: BLE001  统一记录脱敏错误并保留断点
        logging.getLogger(__name__).warning("向量化失败 %s", type(exc).__name__)
        with Sessions.begin() as db:
            job = current(db, jid, attempt)
            if job:
                if isinstance(exc, store.IncompleteIndex):
                    # 持久化断点已失效，重试时按相同子块主键补齐，不重复插入。
                    db.get(IndexRun, jid).written = 0
                    mark_step(db, job, "pending")
                    job.completed = 1
                fail(db, job, "INDEX_UNAVAILABLE")


def cleanup():
    with Sessions.begin() as db:
        row = db.scalar(
            sa.select(PendingRemoval)
            .where(PendingRemoval.after <= now())
            .order_by(PendingRemoval.after)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not row:
            return
        jid = row.run_id
        row.after = now() + timedelta(minutes=2)
    try:
        store.remove(jid)
    except Exception:  # noqa: BLE001  服务恢复后由清理队列继续处理
        return
    with Sessions.begin() as db:
        row = db.get(PendingRemoval, jid)
        if row:
            db.delete(row)
