import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import BoundedSemaphore
from uuid import UUID

from app.core.exceptions import BusinessError, fail
from app.infrastructure.database.base import now
from app.infrastructure.database.session import Sessions
from app.modules.auth.repository import active_session
from app.modules.llm.gateway import check_echo
from app.modules.llm.service import invoke
from app.modules.user.service import find_active

from . import repository as repo
from .batch import decode, prompt, reference
from .model import Segment
from .service import profile_for, start

# 单进程内交接临时授权，避免在数据库、消息队列或磁盘上保存密钥。
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="translation")
slots = BoundedSemaphore(4)


def submit(db, user, vid, data, sid, key):
    if not slots.acquire(blocking=False):
        fail(429, "BUSY", "翻译任务较多，请稍后再试")
    try:
        jid, attempt, pending = start(db, user, vid, data)
        pool.submit(execute, jid, attempt, pending, sid, key)
        return {"id": jid}
    except Exception:
        slots.release()
        raise


def execute(jid, attempt, pending, sid, key):
    try:
        remaining = Counter(n for b in pending for n, _, _ in b.items)
        context, terms = "", {}
        for index, batch in enumerate(pending):
            with Sessions.begin() as db:
                job = repo.current(db, jid, attempt)
                if not job:
                    return
                tr = job.translation
                user = find_active(db, job.owner_id)
                if not active_session(db, {"sub": user.id, "sid": sid}):
                    fail(409, "SESSION_EXPIRED", "请重新授权")
                _, profile = profile_for(db, user, UUID(tr.profile_id), tr.revision)
                job.lease_until = now() + timedelta(minutes=22)
            # 网络请求期间不持有数据库锁，取消和删除可以立即生效。
            with Sessions() as db:
                result, truncated = invoke(
                    db,
                    profile,
                    "translate",
                    key,
                    prompt(batch.items, context),
                    batch.maximum,
                )
            found = decode(batch.items, result)
            check_echo(list(found.values()), key)
            incomplete = len(found) != len(batch.items)
            with Sessions.begin() as db:
                job = repo.current(db, jid, attempt)
                if not job:
                    return
                for (ordinal, part), text in found.items():
                    db.add(
                        Segment(
                            parse_id=tr.parse_id, ordinal=ordinal, part=part, text=text
                        )
                    )
                    remaining[ordinal] -= 1
                    if not remaining[ordinal]:
                        job.completed += 1
                if incomplete or index + 1 == len(pending):
                    job.state = "failed" if incomplete else "succeeded"
                    if incomplete:
                        job.error_code = (
                            "OUTPUT_TRUNCATED" if truncated else "INVALID_SEGMENTS"
                        )
                    job.lease_until = None
                    job.unread = True
                    return
            context = reference(batch.items, found, terms)
    except Exception as exc:  # noqa: BLE001  仅记录异常类型，避免泄露原文和凭据
        logging.getLogger(__name__).warning("翻译中断 %s", type(exc).__name__)
        with Sessions.begin() as db:
            job = repo.current(db, jid, attempt)
            if job:
                job.state = "failed"
                job.unread = True
                job.error_code = (
                    exc.code
                    if isinstance(exc, BusinessError)
                    and exc.code
                    in (
                        "STALE_PROFILE",
                        "SESSION_EXPIRED",
                        "OUTPUT_TRUNCATED",
                        "MODEL_PARAMETERS",
                        "TIMEOUT",
                    )
                    else "OUTCOME_UNKNOWN"
                )
                job.lease_until = None
    finally:
        slots.release()
