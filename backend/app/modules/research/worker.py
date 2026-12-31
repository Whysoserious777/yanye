import logging
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from datetime import timedelta

from sqlalchemy import select

from app.core.exceptions import BusinessError, fail
from app.infrastructure.database.base import now
from app.infrastructure.database.session import Sessions
from app.modules.auth.repository import active_session
from app.modules.llm.service import invoke
from app.modules.parsing.model import Run
from app.modules.reading import prompts
from app.modules.reading import repository as reading
from app.modules.search.schema import Query
from app.modules.search.service import search
from app.modules.task.repository import steps
from app.modules.user.service import find_active

from . import logic
from . import repository as repo
from .service import model

pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="research")


def lease():
    return now() + timedelta(minutes=5)


class Stopped(Exception):
    pass


def launch(*args):
    pool.submit(execute, *args)


def lookup(db, user, query):
    result = search(Query(query=query, limit=10), user, db)
    statuses = result["statuses"]
    items = [
        {
            "title": h.title,
            "year": h.year,
            "source": h.source,
            "abstract": (h.abstract or "")[:800],
            "link": next(iter(h.links), None),
        }
        for h in result["items"][:10]
    ]
    return {"items": items, "statuses": statuses}


def execute(jid, attempt, owner, sid, pid, revision, key, action):
    @contextmanager
    def active():
        with Sessions.begin() as db:
            job = repo.current(db, jid)
            if not job or job.state != "running" or job.attempt != attempt:
                raise Stopped
            job.lease_until = lease()
            yield db, job

    def authorize(db, job):
        user = find_active(db, owner)
        if not active_session(db, {"sid": sid, "sub": owner}):
            fail(401, "SESSION_EXPIRED", "登录已过期")
        if action in ("refine", "resume"):
            return user, None
        _, profile = model(
            db, user, "reader" if job.kind == "compare" else "innovation"
        )
        if profile.id != pid or profile.revision != revision:
            fail(409, "STALE_PROFILE", "模型已变更")
        return user, profile

    def call(op, prompt):
        with active() as (db, job):
            _, profile = authorize(db, job)
        with Sessions() as db:
            return invoke(db, profile, op, key, prompt, 4096)

    def save(index, error=None, final=None):
        with active() as (db, job):
            step = steps(db, job)[index]
            step.state = "failed" if error else "succeeded"
            step.error_code = error
            job.research = deepcopy(data)
            job.completed = sum(s.state == "succeeded" for s in steps(db, job))
            if final:
                job.state = final
                if final == "waiting":
                    job.wait_reason = "critique" if index == 0 else "revision"
                job.error_code = error
                job.lease_until = None
                job.unread = True

    def begin_step(index):
        with active() as (db, job):
            step = steps(db, job)[index]
            step.state = "running"
            step.error_code = None

    def extract(paper):
        while True:
            with active() as (db, job):
                authorize(db, job)
                run = db.scalar(select(Run).where(Run.version_id == paper["id"]))
                if not run or run.state in ("cancelled", "failed"):
                    fail(409, "PARSE_FAILED", "解析失败")
                if run.state == "ready":
                    try:
                        chunks = prompts.summary_chunks(reading.paragraphs(db, run.id))
                    except ValueError:
                        fail(409, "TOO_LONG", "论文超过分块上限")
                    if not chunks:
                        fail(409, "NO_TEXT", "没有正文")
                    break
            time.sleep(2)
        return logic.extract(call, data, chunks)

    index = {"critique": 1, "revision": 2}.get(action, 0)
    try:
        with active() as (db, job):
            data = deepcopy(job.research)
            if job.kind == "compare" and sum("cells" in p for p in data["papers"]) >= 2:
                data["summary_error"] = True
            user, _ = authorize(db, job)
        if job.kind == "compare":
            papers = data["papers"]
            for index, paper in enumerate(papers):
                if paper["id"] not in data["pending"] or "cells" in paper:
                    continue
                begin_step(index)
                try:
                    paper["cells"] = extract(paper)
                    paper["error"] = None
                    paper["order"] = sum("cells" in p for p in papers)
                except BusinessError as e:
                    paper["error"] = e.code
                except (KeyError, TypeError, ValueError, AttributeError):
                    paper["error"] = "INVALID_RESULT"
                save(index, paper["error"])
            index = len(papers)
            covered = sum("cells" in p for p in papers)
            if covered < 2:
                save(
                    index,
                    "INSUFFICIENT_PAPERS",
                    "partial_success" if covered else "failed",
                )
                return
            data["summary_error"] = True
            begin_step(index)
            summary = logic.summarize(call, data)
            data.update(summary=summary, summary_error=False, coverage=covered)
            save(
                index,
                final="succeeded" if covered == len(papers) else "partial_success",
            )
        else:
            if action in ("refine", "resume"):
                begin_step(0)
                with Sessions() as db:
                    data["search"] = lookup(db, user, data["query"])
                if not any(s["status"] == "ok" for s in data["search"]["statuses"]):
                    save(0, "SEARCH_UNAVAILABLE", "failed")
                    return
                save(0, final="waiting")
                return
            begin_step(index)
            data[action] = logic.evaluate(
                call, data, action if action == "critique" else "refine"
            )
            save(index, final="succeeded" if action == "revision" else "waiting")
    except Stopped:
        return
    except Exception as exc:  # noqa: BLE001 后台任务异常仅记录类型并保留进度
        logging.getLogger(__name__).warning("研究任务失败 %s", type(exc).__name__)
        try:
            code = exc.code if isinstance(exc, BusinessError) else "INVALID_RESULT"
            save(index, code, "failed")
        except Stopped:
            return
