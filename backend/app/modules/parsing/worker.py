import logging
from datetime import timedelta
from hashlib import sha256

from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.session import Sessions
from app.infrastructure.storage import pdf_path
from app.modules.storage.model import FileObject

from . import mineru
from . import repository as repo
from .model import Paragraph, Run


def active(db, run):
    version = repo.version(db, run)
    pref = repo.preference(db, version.owner_id)
    jobs = []
    for job, wait in repo.waiters(db, run):
        if job.owner_id != version.owner_id or (
            not run.batch_id
            and wait.grant_id
            and (not pref or pref.grant_id != wait.grant_id)
        ):
            repo.progress(db, job, 0, "failed", "CONSENT_REVOKED")
        else:
            jobs.append(job)
    operations = []
    for op in repo.waiting_operations(db, run):
        if op.owner_id != version.owner_id or (
            not run.batch_id
            and op.grant_id
            and (not pref or pref.grant_id != op.grant_id)
        ):
            op.state = "failed"
            op.error_code = "CONSENT_REVOKED"
            op.lease_until = None
        else:
            operations.append(op)
    if not jobs and not operations:
        run.state = "cancelled"
        run.ticket = None
    return jobs, operations


def fail(db, run, jobs, operations, code):
    run.state = "failed"
    run.ticket = None
    run.error = code
    for job in jobs:
        repo.progress(db, job, min(job.completed, 2), "failed", code)
    for op in operations:
        op.state = "failed"
        op.error_code = code
        op.lease_until = None


def claim():
    with Sessions.begin() as db:
        run = repo.due(db)
        if not run:
            return
        jobs, operations = active(db, run)
        if not jobs and not operations:
            return
        if run.state == "uploading":
            fail(db, run, jobs, operations, "INTERRUPTED")
            return
        if run.polls >= 180:
            fail(db, run, jobs, operations, "OUTCOME_UNKNOWN")
            return
        run.ticket = new_id()
        run.next_poll_at = now() + timedelta(minutes=3)
        run.state = "polling" if run.batch_id else "uploading"
        for job in jobs:
            repo.progress(db, job, 2 if run.batch_id else 1, "running")
        return run.id, run.ticket, run.batch_id


def guard(db, rid, ticket):
    run = db.get(Run, rid, with_for_update=True)
    if run is None or run.ticket != ticket:
        return run, [], []
    jobs, operations = active(db, run)
    return run, jobs, operations


def submit(rid, ticket):
    with Sessions() as db:
        run = db.get(Run, rid)
        if run is None or run.ticket != ticket:
            return
        version = repo.version(db, run)
        file = db.get(FileObject, version.file_id)
        if file.owner_id != version.owner_id:
            raise mineru.Problem("FILE_CHANGED")
        path, digest = pdf_path(file), file.digest
    content = path.read_bytes()
    if sha256(content).hexdigest() != digest:
        raise mineru.Problem("FILE_CHANGED")
    batch, url = mineru.prepare()
    # 申请地址不包含原件。发送前重查授权，先持久化批次以便中断恢复。
    with Sessions.begin() as db:
        run, jobs, operations = guard(db, rid, ticket)
        if not jobs and not operations:
            return
        run.batch_id = batch
    mineru.upload(url, content)


def tick():
    work = claim()
    if not work:
        return False
    rid, ticket, batch = work
    error = rows = None
    try:
        if batch:
            rows = mineru.poll(batch)
        else:
            submit(rid, ticket)
    except mineru.Problem as exc:
        error = str(exc)
    except Exception:  # noqa: BLE001  统一屏蔽供应商敏感信息
        # 不把第三方响应、临时签名或原文写入任务和日志。
        error = "MINERU_UNAVAILABLE"
    with Sessions.begin() as db:
        run, jobs, operations = guard(db, rid, ticket)
        if not jobs and not operations:
            return True
        run.ticket = None
        if error:
            if error == "PARSE_FAILED":
                run.batch_id = None
            elif not batch and run.batch_id:
                error = "OUTCOME_UNKNOWN"
            fail(db, run, jobs, operations, error)
        elif rows == "waiting-file" and run.polls >= 12:
            # 明确尚未接收文件时，等待用户确认后才允许申请新的上传地址。
            run.batch_id = None
            fail(db, run, jobs, operations, "OUTCOME_UNKNOWN")
        elif isinstance(rows, list) and rows:
            from .visuals import references

            paragraphs = [Paragraph(parse_id=rid, **row) for row in rows]
            layout = list(getattr(rows, "visuals", []))
            if not any(v["kind"] == "ref_text" for v in layout) and any(
                r.text.lower() in ("references", "参考文献", "bibliography")
                for r in paragraphs
            ):
                version = repo.version(db, run)
                file = db.get(FileObject, version.file_id)
                if file and file.owner_id == version.owner_id:
                    try:
                        layout.extend(references(pdf_path(file), paragraphs))
                    except Exception:  # noqa: BLE001  本地补图失败时仍保存已解析的段落
                        logging.getLogger(__name__).warning("原件参考文献区域未能恢复")
            run.visuals = layout
            db.add_all(paragraphs)
            run.state = "ready"
            for job in jobs:
                repo.progress(db, job, 3, "succeeded")
            for op in operations:
                op.state = "ready"
                op.error_code = None
                op.lease_until = None
        else:
            run.state = "polling"
            run.polls += 1
            run.next_poll_at = now() + timedelta(seconds=5)
            for job in jobs:
                repo.progress(db, job, 2, "running")
    return True
