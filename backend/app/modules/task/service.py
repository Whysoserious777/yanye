from datetime import UTC
from hashlib import sha256

from app.core.exceptions import fail
from app.infrastructure.database.base import now
from app.infrastructure.database.repository import owned
from app.modules.knowledge.model import schedule_removal

from . import repository as repo
from .model import Job

UNKNOWN = {"OUTCOME_UNKNOWN", "INTERRUPTED"}


def view(job):
    tr = job.translation if job.kind in ("translate", "excerpt") else None
    total = tr.last - tr.first + 1 if tr else 3
    if job.kind == "write":
        total = job.research["total"]
    if job.kind == "compare":
        total = len(job.research["papers"]) + 1
    return {
        "id": job.id,
        "kind": job.kind,
        "project_id": job.project_id,
        **({"manuscript_id": job.research["draft"]} if job.kind == "write" else {}),
        "scenario": job.scenario,
        "state": job.state,
        "created_at": job.created_at.replace(tzinfo=UTC)
        if not job.created_at.tzinfo
        else job.created_at,
        "completed": job.completed,
        "version_id": tr.version_id if tr else None,
        "total": total,
        "current_step": min(job.completed + 1, total),
        "attempt": job.attempt,
        "unread": job.unread,
        "error_code": job.error_code,
        "wait_reason": job.wait_reason,
        "cancel_reason": job.cancel_reason,
        "risk": job.error_code in UNKNOWN or job.cancel_reason in ("inflight", "admin_inflight"),
    }


def submit(db, user, data, key):
    digest = sha256(data.model_dump_json().encode()).hexdigest()
    job = repo.insert(
        db,
        Job(
            owner_id=user.id,
            kind=data.kind,
            scenario=data.scenario,
            idempotency_key=str(key),
            payload_digest=digest,
        ),
    )
    db.commit()
    if job.payload_digest != digest:
        fail(409, "IDEMPOTENCY_CONFLICT", "提交标识已用于其他任务")
    return view(job)


def listing(db, user, page):
    return repo.listing(db, user.id, page, view)


def detail(db, user, job_id):
    job = owned(db, user, Job, job_id)
    repo.refresh(db, job)
    return dict(
        **view(job),
        steps=[
            {
                "index": s.step_key,
                "state": s.state,
                "error_code": s.error_code,
                "output_ref": s.output_ref,
            }
            for s in repo.steps(db, job)
        ],
    )


def decide(db, user, job_id, action, data, *, administrative=False):
    job = owned(db, user, Job, job_id)

    def conflict():
        fail(409, "JOB_CHANGED", "任务状态已变化，请刷新后操作")

    if job.kind == "write" and action in ("retry", "continue"):
        fail(409, "WRITE_APPROVAL", "请在写作工作台核对章节后继续")
    if job.kind in ("compare", "refine") and action in ("retry", "continue"):
        fail(409, "RESEARCH_APPROVAL", "请在课题页重新预览并授权")

    if job.kind in ("translate", "excerpt") and action in ("retry", "continue"):
        fail(409, "TRANSLATE_APPROVAL", "请从译文页重新授权")
    if job.kind == "parse" and action in ("retry", "continue"):
        fail(409, "PARSE_APPROVAL", "请在原文阅读页重新确认解析")
    if job.kind == "index" and not job.completed and action in ("retry", "continue"):
        fail(409, "INDEX_APPROVAL", "请在原文阅读页重试向量化")
    if job.attempt != data.attempt:
        conflict()
    values = {"unread": False}
    step = None
    if action == "read":
        if not job.unread:
            return view(job)
    elif action == "cancel":
        if job.state not in ("queued", "waiting", "running"):
            conflict()
        values.update(
            state="cancelled", lease_until=None, wait_reason=None, cancel_reason="user"
        )
        if job.kind == "write" and job.state == "running":
            values["cancel_reason"] = "inflight"
        if administrative:
            values["cancel_reason"] = "admin_inflight" if values["cancel_reason"] == "inflight" else "admin"
            values["unread"] = True
        step = "cancelled"
    else:
        if job.state != ("waiting" if action == "continue" else "failed"):
            conflict()
        if job.error_code in UNKNOWN and not data.confirm_risk:
            fail(409, "CONFIRM_RISK", "上次执行结果未知，重试可能重复计费，请先确认")
        values.update(
            state="queued", error_code=None, wait_reason=None, next_run_at=now()
        )
        step = "pending"
    if not repo.change(db, job, **values):
        conflict()
    if job.kind == "index" and action == "cancel" and job.completed:
        schedule_removal(db, job.id, job.state == "running")
    if job.kind == "compare" and action == "cancel":
        for child_id in job.research.get("waiters", {}).values():
            child = owned(db, user, Job, child_id)
            if child.state in ("queued", "running"):
                repo.change(db, child, state="cancelled", cancel_reason="user")
    if step and job.kind in ("compare", "refine"):
        for item in repo.steps(db, job):
            if item.state in ("pending", "running"):
                item.state = step
    elif step:
        repo.mark_step(db, job, step)
    db.commit()
    repo.refresh(db, job)
    return view(job)
