from sqlalchemy import select, update
from sqlalchemy.orm import contains_eager

from app.core.exceptions import fail
from app.infrastructure.database.base import now
from app.infrastructure.database.repository import owned
from app.modules.paper.model import Paper, PaperVersion
from app.modules.parsing.model import Paragraph, Run
from app.modules.task.model import Job

from .model import Segment, Translation


def source(db, user, vid):
    version = owned(db, user, PaperVersion, vid)
    run = db.scalar(
        select(Run).where(Run.version_id == version.id, Run.state == "ready")
    )
    if not run:
        fail(409, "PARSE_REQUIRED", "请先在原文页完成解析，再打开翻译。")
    rows = db.scalars(
        select(Paragraph)
        .where(Paragraph.parse_id == run.id)
        .order_by(Paragraph.ordinal)
    ).all()
    if not rows:
        fail(409, "NO_TEXT", "没有可翻译的段落")
    return db.get(Paper, version.paper_id).title, run.id, rows


def visual(db, user, vid, index):
    version = owned(db, user, PaperVersion, vid)
    run = db.scalar(
        select(Run).where(Run.version_id == version.id, Run.state == "ready")
    )
    if not run or not 0 <= index < len(run.visuals or []):
        fail(404, "NO_VISUAL", "图表不存在")
    return run.visuals[index]


def visuals(db, rid):
    return db.get(Run, rid).visuals or []


def original(db, user, vid):
    from app.infrastructure.storage import pdf_path
    from app.modules.storage.model import FileObject

    version = owned(db, user, PaperVersion, vid)
    return pdf_path(owned(db, user, FileObject, version.file_id))


def results(db, rid):
    return {
        (s.ordinal, s.part): s.text
        for s in db.scalars(select(Segment).where(Segment.parse_id == rid))
    }


def history(db, rid):
    return db.execute(
        select(Job, Translation)
        .join(Translation)
        .options(contains_eager(Job.translation))
        .where(Translation.parse_id == rid)
        .order_by(Job.created_at.desc())
    ).all()


def recover(db):
    db.execute(
        update(Job)
        .where(
            Job.kind.in_(["translate", "excerpt"]),
            Job.state == "running",
            Job.lease_until <= now(),
        )
        .values(state="failed", error_code="INTERRUPTED", unread=True, lease_until=None)
    )


def current(db, jid, attempt):
    return db.scalar(
        select(Job)
        .where(Job.id == jid, Job.state == "running", Job.attempt == attempt)
        .with_for_update()
    )
