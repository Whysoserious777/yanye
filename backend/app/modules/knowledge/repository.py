import sqlalchemy as sa

from app.modules.paper.model import CurrentVersion
from app.modules.parsing.model import Paragraph, Run
from app.modules.task.model import Job

from .chunks import STRATEGY
from .embedding import DIGEST
from .model import Chunk, IndexRun


def next_ready(db):
    # 已取消或失败的任务保留用户选择，避免重复创建任务。
    existing = sa.exists().where(
        IndexRun.version_id == CurrentVersion.version_id,
        IndexRun.model_digest == DIGEST,
        IndexRun.strategy == STRATEGY,
    )
    return db.execute(
        sa.select(CurrentVersion.owner_id, CurrentVersion.version_id)
        .join(Run, Run.version_id == CurrentVersion.version_id)
        .where(Run.state == "ready", ~existing)
        .order_by(Run.created_at, Run.id)
        .limit(1)
    ).first()


def jobs(owner):
    return (
        sa.select(Job)
        .join(IndexRun, IndexRun.job_id == Job.id)
        .where(
            Job.owner_id == owner,
            Job.kind == "index",
            IndexRun.model_digest == DIGEST,
            IndexRun.strategy == STRATEGY,
        )
    )


def latest(db, owner, version):
    return db.scalar(
        jobs(owner)
        .where(IndexRun.version_id == version)
        .order_by(Job.created_at.desc(), Job.id.desc())
        .limit(1)
    )


def scope(owner):
    return (
        jobs(owner)
        .join(CurrentVersion, CurrentVersion.version_id == IndexRun.version_id)
        .where(CurrentVersion.owner_id == owner, Job.state == "succeeded")
        .with_only_columns(Job.id, IndexRun.version_id)
    )


def fragments():
    return (
        sa.select(Chunk, Paragraph)
        .select_from(Chunk)
        .join(IndexRun, IndexRun.job_id == Chunk.run_id)
        .join(Run, Run.version_id == IndexRun.version_id)
        .join(
            Paragraph,
            sa.and_(Paragraph.parse_id == Run.id, Paragraph.ordinal == Chunk.ordinal),
        )
        .where(Run.state == "ready")
    )


def original(chunk, row):
    return row.text[chunk.start_char : chunk.end_char]


def resolve(db, owner, keys):
    allowed = dict(db.execute(scope(owner)).all())
    targets = {}
    for key in keys:
        run, _, seq = key.partition(":")
        if run in allowed and seq.isdecimal() and len(seq) < 10:
            targets[(run, int(seq))] = key
    if not targets:
        return []
    matches = {}
    stmt = fragments().where(sa.tuple_(Chunk.run_id, Chunk.seq).in_(list(targets)))
    for c, p in db.execute(stmt):
        matches[targets[c.run_id, c.seq]] = {
            "version_id": allowed[c.run_id],
            "page_no": p.page_no,
            "section_path": p.section_path,
            "bbox": p.bbox,
            "ordinal": p.ordinal,
            "start_char": c.start_char,
            "end_char": c.end_char,
            "text": original(c, p),
        }
    return [matches[k] for k in keys if k in matches][:5]


def allowed_runs(db, owner):
    return dict(db.execute(scope(owner)).all())


def run_for(db, jid):
    return db.get(IndexRun, jid)
