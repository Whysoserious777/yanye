import logging
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import BoundedSemaphore, Lock
from uuid import UUID

from app.core.exceptions import BusinessError, fail
from app.infrastructure.database.base import now
from app.infrastructure.database.session import Sessions
from app.modules.auth.repository import active_session
from app.modules.llm.service import invoke
from app.modules.parsing.model import Run
from app.modules.user.service import find_active

from . import prompts
from . import repository as repo
from .model import Evidence
from .service import profile_for

# 与翻译相同，单进程内只保留临时授权，任务完成后立即释放名额。
pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="reading")
slots = BoundedSemaphore(4)
lock = Lock()
active_ops: set[str] = set()

SAFE_CODES = {
    "STALE_PROFILE",
    "SESSION_EXPIRED",
    "UNAUTHORIZED",
    "OUTPUT_TRUNCATED",
    "MODEL_PARAMETERS",
    "TIMEOUT",
    "INCOMPATIBLE",
    "RATE_LIMIT",
    "AUTH_FAILED",
    "MODEL_UNAVAILABLE",
    "UNAVAILABLE",
}


def launch(op_id, key, sid):
    """提交后台执行；同一进程内同一操作只启动一个线程。调用前须占用一个名额。"""
    with lock:
        if op_id in active_ops:
            return False
        active_ops.add(op_id)
    try:
        pool.submit(_run, op_id, key, sid)
    except Exception:
        with lock:
            active_ops.discard(op_id)
        raise
    return True


def _run(op_id, key, sid):
    try:
        execute(op_id, key, sid)
    finally:
        with lock:
            active_ops.discard(op_id)
        slots.release()


def _mark_failed(op, code):
    op.state = "failed"
    op.error_code = code
    op.lease_until = None


def execute(op_id, key, sid):
    try:
        while True:
            state, prepared = _prepare(op_id, sid)
            if state == "wait":
                time.sleep(0.6)
                continue
            if state == "stop":
                return
            _answer(op_id, key, sid, prepared)
            return
    except Exception as exc:  # noqa: BLE001  仅记录异常类型，避免泄露原文和凭据
        code = (
            exc.code
            if isinstance(exc, BusinessError) and exc.code in SAFE_CODES
            else "OUTCOME_UNKNOWN"
        )
        logging.getLogger(__name__).warning("阅读操作中断 %s", type(exc).__name__)
        with Sessions.begin() as db:
            op = repo.current(db, op_id)
            if op and op.state in ("ready", "running"):
                _mark_failed(op, code)


def _prepare(op_id, sid):
    with Sessions.begin() as db:
        op = repo.current(db, op_id)
        if op is None or op.state in ("succeeded", "failed", "cancelled"):
            return "stop", None
        if op.state == "waiting_parse":
            run = db.get(Run, op.parse_id) if op.parse_id else None
            if run is None:
                _mark_failed(op, "PARSE_FAILED")
                return "stop", None
            if run.state == "failed":
                _mark_failed(op, run.error or "PARSE_FAILED")
                return "stop", None
            if run.state == "cancelled":
                _mark_failed(op, "PARSE_CANCELLED")
                return "stop", None
            if run.state != "ready":
                return "wait", None
            op.state = "ready"
            op.lease_until = None
        if op.state != "ready":
            # running 表示已有线程在执行；等待它完成或由租约回收，绝不重复调用。
            return "stop", None
        try:
            if not active_session(db, {"sub": op.owner_id, "sid": sid}):
                fail(409, "SESSION_EXPIRED", "请重新授权")
            user = find_active(db, op.owner_id)
            _, profile = profile_for(db, user, UUID(op.profile_id), op.revision)
            if not op.parse_id:
                _mark_failed(op, "NO_TEXT")
                return "stop", None
            rows = repo.paragraphs(db, op.parse_id)
            if not rows:
                _mark_failed(op, "NO_TEXT")
                return "stop", None
            language = (op.params or {}).get("language", "zh")
            try:
                chunks = prompts.summary_chunks(rows)
            except ValueError:
                _mark_failed(op, "TOO_LONG")
                return "stop", None
            op.state = "running"
            op.lease_until = now() + timedelta(minutes=5)
            return "run", {
                "id": op.id,
                "profile": profile,
                "rows": rows,
                "chunks": chunks,
                "language": language,
            }
        except BusinessError as exc:
            _mark_failed(op, exc.code if exc.code in SAFE_CODES else "OUTCOME_UNKNOWN")
            return "stop", None


def _alive(op_id, sid, touch=True):
    with Sessions.begin() as db:
        op = repo.current(db, op_id)
        if op is None or op.state != "running":
            return False
        if not active_session(db, {"sub": op.owner_id, "sid": sid}):
            _mark_failed(op, "SESSION_EXPIRED")
            return False
        if touch:
            op.lease_until = now() + timedelta(minutes=5)
        return True


def _call(profile, key, prompt, maximum):
    with Sessions() as db:
        return invoke(db, profile, "summary", key, prompt, maximum)


def _answer(op_id, key, sid, prepared):
    profile = prepared["profile"]
    language = prepared["language"]
    chunks = prepared["chunks"]
    rows = prepared["rows"]
    valid = {row.ordinal for row in rows}
    partials = []
    fallback = []
    if len(chunks) == 1:
        if not _alive(op_id, sid):
            return
        out = _call(
            profile,
            key,
            prompts.summary_prompt(chunks[0], language),
            4096,
        )
    else:
        for index, chunk in enumerate(chunks, 1):
            if not _alive(op_id, sid):
                return
            out = _call(
                profile,
                key,
                prompts.partial_prompt(chunk, language, index, len(chunks)),
                2048,
            )
            chunk_valid = {row.ordinal for row in chunk}
            cleaned, _ = prompts.sanitize(out["answer"], chunk_valid)
            fallback.extend(
                prompts.order_refs(
                    cleaned, out.get("used", []), chunk_valid, limit=200
                )
            )
            partials.append({"answer": cleaned, "used": out.get("used", [])})
        if not _alive(op_id, sid):
            return
        out = _call(profile, key, prompts.merge_prompt(partials, language), 4096)
    cleaned, _ = prompts.sanitize(out["answer"], valid)
    refs = prompts.order_refs(cleaned, out.get("used", []), valid)
    if not refs and fallback:
        # 合并阶段未保留引用时，仍展示各分片确实使用过的证据。
        refs = list(dict.fromkeys(fallback))[:80]
    _save(op_id, prepared, cleaned, refs)


def _save(op_id, prepared, text, refs):
    with Sessions.begin() as db:
        op = repo.current(db, op_id)
        if op is None or op.state != "running":
            # 已取消或已结束，迟到响应不得写回。
            return
        rows = {row.ordinal: row for row in prepared["rows"]}
        pairs = []
        for ref in refs:
            row = rows.get(ref)
            if not row:
                continue
            evidence = Evidence(
                owner_id=op.owner_id,
                version_id=op.version_id,
                parse_id=op.parse_id,
                paragraph_ordinal=row.ordinal,
                page_no=row.page_no,
                bbox=row.bbox,
                section_path=row.section_path,
                quote=row.text,
                start_char=0,
                end_char=len(row.text),
                kind="summary",
            )
            db.add(evidence)
            db.flush()
            pairs.append({"ref": ref, "id": evidence.id})
        op.result = {
            "text": text,
            "language": prepared["language"],
            "evidence": pairs,
        }
        op.state = "succeeded"
        op.error_code = None
        op.lease_until = None
