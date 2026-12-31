from hashlib import sha256
from uuid import uuid4

from app.core.exceptions import fail
from app.infrastructure.database.repository import add, owned
from app.modules.paper.model import PaperVersion
from app.modules.parsing import repository as parses
from app.modules.parsing import service as parsing
from app.modules.parsing.schema import Approval
from app.modules.task import repository as tasks
from app.modules.task.model import Job
from app.modules.task.service import view
from app.modules.user.service import lock_owner

from . import embedding, store
from . import repository as repo
from .chunks import STRATEGY
from .model import IndexRun


def enqueue_ready(db):
    candidate = repo.next_ready(db)
    if not candidate:
        return
    owner, version = candidate
    user = lock_owner(db, owner)
    if not user or repo.latest(db, owner, version):
        return
    # 取得账号锁后再确认版本及解析状态，后台任务绝不发起外部解析。
    if repo.next_ready(db) == candidate:
        return submit(version, Approval(), db, user, uuid4())


def rank(data, user, db):
    for hit in data.items:
        hit.verify(user.id)
    db.commit()
    try:
        return {"order": embedding.rank(data.query, data.items)}
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        fail(503, "EMBEDDING_UNAVAILABLE", "向量排序暂不可用，已保留检索结果")


def search(data, db, user):
    owner = user.id
    allowed = repo.allowed_runs(db, owner)
    if not allowed:
        return {"items": [], "indexed": 0}
    db.commit()
    try:
        expr = store.scope(owner, list(allowed.values()), list(allowed))
        keys = store.search(expr, embedding.embed([data.query])[0], data.query)
    except Exception:  # noqa: BLE001  隔离向量服务与 SDK 异常，不返回内部地址或原文
        fail(503, "INDEX_UNAVAILABLE", "片段检索暂不可用，仍可按标题搜索")
    return {"items": repo.resolve(db, owner, keys), "indexed": len(allowed)}


def status(version_id, db, user):
    version = owned(db, user, PaperVersion, version_id)
    job = repo.latest(db, user.id, version.id)
    if not job:
        return {"state": "idle"}
    run = repo.run_for(db, job.id)
    return dict(view(job), written=run.written, chunks=run.total)


def submit(version_id, data, db, user, idempotency_key):
    lock_owner(db, user.id)
    version = owned(db, user, PaperVersion, version_id)
    run = parses.find(db, version, True)
    digest = sha256(
        ("index:" + version.id + data.model_dump_json()).encode()
    ).hexdigest()
    old = parses.previous(db, user.id, idempotency_key)
    if old:
        if old.payload_digest != digest:
            fail(409, "IDEMPOTENCY_CONFLICT", "提交标识已用于其他任务")
        return view(old)
    current = repo.latest(db, user.id, version.id)
    if current and current.state in ("succeeded", "queued", "running"):
        return view(current)
    if current and current.state == "failed" and current.completed:
        fail(409, "INDEX_RETRY", "请在任务中心重试已有批次")
    ready = run and run.state == "ready"
    permission = None
    if not ready:
        run, permission = parsing.prepare(db, user, version, run, data)
    job = tasks.insert(
        db,
        Job(
            owner_id=user.id,
            kind="index",
            scenario=version.filename[:24],
            idempotency_key=str(idempotency_key),
            payload_digest=digest,
        ),
    )
    if job.payload_digest != digest:
        fail(409, "IDEMPOTENCY_CONFLICT", "提交标识已用于其他任务")
    parses.link(
        db, job, run, None if data.approve and not data.remember else permission
    )
    add(
        db,
        IndexRun(
            job_id=job.id,
            version_id=version.id,
            model_digest=embedding.DIGEST,
            strategy=STRATEGY,
        ),
    )
    if ready:
        tasks.mark_step(db, job, "succeeded")
        job.completed = 1
    db.commit()
    return view(job)


def retrieve(db, owner, version, question):
    run = repo.ready_run(db, owner, version)
    if not run:
        job = repo.latest(db, owner, version)
        if job and job.state in ("failed", "cancelled"):
            fail(
                409, "INDEX_STOPPED", "全文检索准备失败或已取消，请在阅读页重试或恢复。"
            )
        fail(409, "INDEX_PENDING", "正在准备全文检索，请稍后再问，或先使用选段问答。")
    db.commit()
    expr = store.scope(owner, [version], [run])
    try:
        vector = embedding.embed([question])[0]
    except (OSError, ValueError, KeyError, TypeError, OverflowError, IndexError):
        vector = None
    routes = []
    keys = store.search(expr, vector, question, routes=routes)
    if not routes:
        fail(503, "SEARCH_UNAVAILABLE", "全文检索暂不可用，请稍后重试或使用选段问答。")
    rows = repo.context(db, owner, version, run, keys)
    method = "hybrid" if len(routes) == 2 else routes[0]
    return run, method, rows
