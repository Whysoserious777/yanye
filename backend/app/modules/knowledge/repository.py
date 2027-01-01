import sqlalchemy as sa

from app.modules.paper.model import CurrentVersion
from app.modules.parsing.model import Paragraph, Run
from app.modules.task.model import Job

from .chunks import SUPPORTED
from .embedding import DIGEST
from .model import Chunk, IndexRun


def next_ready(db):
    # 已取消或失败的任务保留用户选择，避免重复创建任务。
    existing = sa.exists().where(
        IndexRun.version_id == CurrentVersion.version_id,
        IndexRun.model_digest == DIGEST,
        IndexRun.strategy.in_(SUPPORTED),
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
            IndexRun.strategy.in_(SUPPORTED),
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


def resolve(db, owner, keys, *, limit=5):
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
            "parent": c.parent,
            "page_no": p.page_no,
            "section_path": p.section_path,
            "bbox": p.bbox,
            "ordinal": p.ordinal,
            "start_char": c.start_char,
            "end_char": c.end_char,
            "text": original(c, p),
        }
    return [matches[k] for k in keys if k in matches][:limit]


def allowed_runs(db, owner):
    return dict(db.execute(scope(owner)).all())


def run_for(db, jid):
    return db.get(IndexRun, jid)


def ready_run(db, owner, version):
    return db.scalar(scope(owner).where(IndexRun.version_id == version))


def context(db, owner, version, run, keys):
    # 只接受当前批次的真实子块，先验权再补充同一父块的上下文。
    seqs = {}
    for key in keys:
        batch, _, n = key.partition(":")
        if batch == run and n.isascii() and n.isdecimal() and len(n) < 10:
            seqs.setdefault(int(n), len(seqs))
    if not seqs:
        return []
    allowed = (
        scope(owner).where(IndexRun.version_id == version).with_only_columns(Job.id)
    )
    stmt = sa.select(Chunk.seq, Chunk.parent).where(
        Chunk.run_id == run, Chunk.run_id.in_(allowed), Chunk.seq.in_(seqs)
    )
    hits = sorted(db.execute(stmt), key=lambda row: seqs[row.seq])[:5]
    parents = list(dict.fromkeys(hit.parent for hit in hits))
    if not parents:
        return []
    rows = db.execute(
        fragments()
        .where(
            Chunk.run_id == run, Chunk.run_id.in_(allowed), Chunk.parent.in_(parents)
        )
        .order_by(Chunk.seq)
    )
    # 合并同一父块内连续的段落切片，避免短句被拆成大量引用编号。
    groups = {parent: [] for parent in parents}
    priority = {hit.seq: i for i, hit in enumerate(hits)}
    context_rank = len(hits)
    for chunk, paragraph in rows:
        group = groups[chunk.parent]
        start = chunk.start_char
        rank = priority.get(chunk.seq, context_rank)
        if group and group[-1][0].ordinal == paragraph.ordinal and group[-1][2] > start:
            # 重叠区优先归给直接命中的切片，避免阅读问答重复发送。
            prev, a, b, r = group[-1]
            if rank < r:
                group[-1] = (prev, a, start, r)
            else:
                start = b
        if (
            group
            and group[-1][0].ordinal == paragraph.ordinal
            and group[-1][2] == start
            and group[-1][3] == rank == context_rank
        ):
            start = group.pop()[1]
        group.append((paragraph, start, chunk.end_char, rank))
    # 与阅读模块的最大引用数一致，优先保留命中段落。
    pieces = sorted(
        (piece for group in groups.values() for piece in group),
        key=lambda piece: piece[3],
    )
    return [piece[:3] for piece in pieces[:80]]
