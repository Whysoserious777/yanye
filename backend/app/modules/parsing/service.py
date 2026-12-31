from hashlib import sha256

from app.core.exceptions import fail
from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.repository import add, owned
from app.modules.paper.model import PaperVersion
from app.modules.task.model import Job
from app.modules.task.repository import insert
from app.modules.task.service import UNKNOWN, view
from app.modules.user.service import lock_owner

from . import repository as repo
from .model import Consent, Run


def grant(db, user):
    pref = repo.preference(db, user.id)
    return pref.grant_id if pref else None


def revoke(db, user):
    lock_owner(db, user.id)
    pref = repo.preference(db, user.id)
    if pref:
        pref.grant_id = None
        db.commit()
    return {"remembered": False}


def status(db, user, vid, page):
    version = owned(db, user, PaperVersion, vid)
    run = repo.find(db, version)
    result = {
        "state": run.state if run else "idle",
        "remembered": bool(grant(db, user)),
        "filename": version.filename,
        "version": version.version_no,
        "items": [],
        "next_cursor": None,
        "error": run.error if run else None,
    }
    if page is not None and run and run.state == "ready":
        result.update(repo.results(db, run, page))
    return result


def submit(db, user, vid, data, key):
    lock_owner(db, user.id)
    version = owned(db, user, PaperVersion, vid)
    run = repo.find(db, version, True)
    digest = sha256(
        ("parse:" + version.id + data.model_dump_json()).encode()
    ).hexdigest()
    old = repo.previous(db, user.id, key)
    if old:
        if old.payload_digest != digest:
            fail(409, "IDEMPOTENCY_CONFLICT", "提交标识已用于其他任务")
        return view(old)
    if run and run.state == "ready":
        return {"state": "ready"}
    run, permission = prepare(db, user, version, run, data)
    return create_job(db, user, version, data, key, digest, run, permission)


def prepare(db, user, version, run, data):
    """在已锁定账号和版本的事务中核对授权，复用同一解析批次。"""
    permission = grant(db, user)
    if not data.approve and (not permission or data.remember):
        fail(
            409, "CONFIRMATION_REQUIRED", "请确认将此版本的完整 PDF 发送给 MinerU 解析"
        )
    if run and run.error in UNKNOWN and not data.confirm_risk:
        fail(409, "CONFIRM_RISK", "上次上传结果未知，请确认重复提交风险")
    if data.remember and not permission:
        pref = repo.preference(db, user.id) or add(db, Consent(owner_id=user.id))
        pref.grant_id = new_id()
        permission = pref.grant_id
    if not run:
        run = add(db, Run(version_id=version.id))
    elif run.state in ("failed", "cancelled"):
        run.state = "polling" if run.batch_id else "queued"
        run.error = None
        run.polls = 0
        run.next_poll_at = now()
    return run, permission


def create_job(db, user, version, data, key, digest, run, permission):
    job = insert(
        db,
        Job(
            owner_id=user.id,
            kind="parse",
            scenario=f"V{version.version_no} · {version.filename}"[:24],
            idempotency_key=str(key),
            payload_digest=digest,
        ),
    )
    if job.payload_digest != digest:
        fail(409, "IDEMPOTENCY_CONFLICT", "提交标识已用于其他任务")
    repo.link(db, job, run, None if data.approve and not data.remember else permission)
    db.commit()
    return view(job)
