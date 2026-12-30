import time
from datetime import timedelta

from app.infrastructure.database import registry  # noqa: F401  注册外键依赖的实体
from app.infrastructure.database.base import now
from app.infrastructure.database.session import Sessions
from app.modules.task import repository as repo
from app.modules.task.model import Job


def lease():
    return now() + timedelta(seconds=30)


def claim():
    with Sessions() as db:
        expired = repo.candidate(db, expired=True)
        if expired and repo.change(
            db,
            expired,
            Job.lease_until <= now(),
            state="failed",
            lease_until=None,
            unread=True,
            error_code="INTERRUPTED",
        ):
            repo.mark_step(db, expired, "failed", "INTERRUPTED")
        job = repo.candidate(db)
        ticket = None
        if job and repo.change(
            db, job, state="running", attempt=job.attempt + 1, lease_until=lease()
        ):
            repo.mark_step(db, job, "running")
            ticket = (job.id, job.attempt + 1)
        db.commit()
        return ticket


def simulate(scenario, attempt, index):
    time.sleep(1)
    if index == 1 and attempt == 1:
        return {
            "fail": "MOCK_FAILED",
            "unknown": "OUTCOME_UNKNOWN",
            "confirm": "user_confirmation",
        }.get(scenario)


def finish(job_id, attempt, index, result):
    with Sessions() as db:
        job = db.get(Job, job_id)
        if job.state != "running" or job.attempt != attempt or job.completed != index:
            return False
        waiting = result == "user_confirmation"
        error = None if waiting else result
        done = index + int(result is None)
        state = (
            "waiting"
            if waiting
            else "failed"
            if error
            else "succeeded"
            if done == 3
            else "running"
        )
        more = state == "running"
        if not repo.change(
            db,
            job,
            Job.lease_until > now(),
            state=state,
            completed=done,
            lease_until=lease() if more else None,
            unread=not more,
            error_code=error,
            wait_reason=result if waiting else None,
        ):
            return False
        repo.mark_step(
            db,
            job,
            state if result else "succeeded",
            error,
            None if result else f"mock/{job_id}/{index}",
        )
        if more:
            job.completed = done
            repo.mark_step(db, job, "running")
        db.commit()
        return more


def execute(job_id, attempt, handler=simulate):
    while True:
        with Sessions() as db:
            job = db.get(Job, job_id)
            if (
                job.state != "running"
                or job.attempt != attempt
                or not repo.change(
                    db, job, Job.lease_until > now(), lease_until=lease()
                )
            ):
                return
            index, scenario = job.completed, job.scenario
            db.commit()
        # 在事务外执行，取消或租约失效后丢弃迟到响应。
        result = handler(scenario, attempt, index)
        if not finish(job_id, attempt, index, result):
            return
