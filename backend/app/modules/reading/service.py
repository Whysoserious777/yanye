from datetime import UTC

from app.core.exceptions import fail
from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.repository import add, owned
from app.modules.auth.repository import active_session
from app.modules.knowledge import repository as knowledge_repo
from app.modules.knowledge.service import retrieve
from app.modules.llm.model import ModelProfile
from app.modules.llm.service import invoke, preferences
from app.modules.paper.model import PaperVersion
from app.modules.parsing import repository as parse_repo
from app.modules.parsing.model import Consent, Run
from app.modules.parsing.service import grant
from app.modules.task.service import UNKNOWN
from app.modules.user.service import lock_owner

from . import chat, prompts
from . import repository as repo
from .locate import locate
from .model import Evidence, ShortOperation

ERRORS = {
    "CONSENT_REVOKED": "MinerU 解析授权已撤销，请重新发起。",
    "PARSE_FAILED": "MinerU 解析失败，原件仍可阅读。",
    "PARSE_CANCELLED": "论文解析已取消。",
    "NO_TEXT": "没有可用于总结的正文。",
    "PARSE_REQUIRED": "全文问答需要先解析论文，请点击阅读器顶部的「解析」。",
    "PARSE_PENDING": "论文正在解析，请稍候再试。",
    "TOO_LONG": "论文正文过长，暂时无法一次生成总结。",
    "OUTCOME_UNKNOWN": "上次调用结果未知，重试前请确认可能重复计费。",
    "INTERRUPTED": "服务中断，结果可能未知；重试前需确认可能重复计费。",
    "TIMEOUT": "模型响应超时，结果可能未知；重试前需确认可能重复计费。",
    "STALE_PROFILE": "模型配置已变更，请重新选择。",
    "SESSION_EXPIRED": "登录状态已变化，请重新发起。",
    "UNAUTHORIZED": "请重新登录。",
    "OUTPUT_TRUNCATED": "模型输出达到上限，请尝试支持短回答的非思考模型。",
    "MODEL_PARAMETERS": "模型拒绝请求，请核对模型名称、兼容协议和思考模式参数。",
    "RATE_LIMIT": "服务限流或余额不足，请稍后重试。",
    "AUTH_FAILED": "认证失败，请检查密钥和权限。",
    "MODEL_UNAVAILABLE": "模型不可用，请检查模型名称或服务状态。",
    "INCOMPATIBLE": "模型接口或返回格式不兼容。",
    "UNAVAILABLE": "外部服务暂不可用。",
    "MINERU_NOT_CONFIGURED": "部署端尚未配置 MinerU Token，请联系管理员。",
    "INVALID_ENDPOINT": "文件服务地址未通过安全校验。",
    "RESULT_LIMIT": "解析结果超过大小上限。",
    "INVALID_RESULT": "解析结果格式异常。",
    "FILE_CHANGED": "原件已变化，请重新解析。",
}


def message(code):
    if not code:
        return None
    return ERRORS.get(code, "操作未完成，请稍后重试。")


def _utc(value):
    return value.replace(tzinfo=UTC) if value and not value.tzinfo else value


def profile_for(db, user, pid, revision):
    prefs = preferences(db, user)
    if prefs.bindings.get("reader", prefs.main_profile_id) != pid:
        fail(409, "STALE_PROFILE", "阅读模型已切换，请重新选择")
    profile = owned(db, user, ModelProfile, pid)
    if not profile.tested or profile.revision != revision:
        fail(409, "STALE_PROFILE", "请先重新测试阅读模型")
    return prefs, profile


def result_view(db, owner, result):
    data = result or {}
    pairs = data.get("evidence") or []
    rows = repo.evidence(db, owner, [pair["id"] for pair in pairs])
    evidence = []
    for pair in pairs:
        row = rows.get(pair.get("id"))
        if not row:
            continue
        evidence.append(
            {
                "id": row.id,
                "ref": pair.get("ref"),
                "page_no": row.page_no,
                "paragraph_ordinal": row.paragraph_ordinal,
                "section": row.section_path,
                "quote": row.quote,
                "bbox": row.bbox,
                "start_char": row.start_char,
                "end_char": row.end_char,
            }
        )
    view = {
        "summary": data.get("text", ""),
        "language": data.get("language", "zh"),
        "evidence": evidence,
    }
    if data.get("sufficient") is not None:
        view["sufficient"] = bool(data["sufficient"])
    return view


def _ask_response(db, user, data, text, sufficient, pairs):
    result = result_view(
        db,
        user.id,
        {
            "text": text,
            "language": data.language,
            "evidence": pairs,
            "sufficient": bool(sufficient),
        },
    )
    return {
        "answer": result["summary"],
        "sufficient": result["sufficient"],
        "mode": data.mode,
        "language": result["language"],
        "evidence": result["evidence"],
    }


def view_operation(db, op):
    view = {
        "id": op.id,
        "kind": op.kind,
        "state": op.state,
        "version_id": op.version_id,
        "created_at": _utc(op.created_at),
        "updated_at": _utc(op.updated_at),
        "error_code": op.error_code,
        "error": message(op.error_code) if op.error_code else None,
        "language": (op.params or {}).get("language"),
        "result": result_view(db, op.owner_id, op.result)
        if op.state == "succeeded" and op.result
        else None,
    }
    if op.parse_id:
        run = repo.run(db, op.parse_id)
        if run:
            view["parse"] = {"state": run.state, "error": run.error}
    return view


def summary_state(db, user, vid):
    version = owned(db, user, PaperVersion, vid)
    op = repo.latest_summary(db, version.id)
    active = repo.active_summaries(db, version.id)
    latest = repo.latest(db, version.id, "summary")
    summary = None
    if op and op.result:
        summary = {
            "id": op.id,
            "created_at": _utc(op.created_at),
            **result_view(db, op.owner_id, op.result),
        }
    return {
        "summary": summary,
        "active": view_operation(db, active[0]) if active else None,
        "latest": view_operation(db, latest) if latest else None,
    }


def _prepare_parse(db, user, version, data):
    """为总结准备内部解析批次；已经上传的批次直接复用，不再要求新的外传授权。"""
    run = parse_repo.find(db, version, True)
    if run and run.state == "ready":
        return run, None
    active = bool(run and run.state in ("queued", "uploading", "polling"))
    if active and run.batch_id:
        return run, None
    permission = grant(db, user)
    if not data.approve_parse and (not permission or data.remember_parse):
        fail(
            409, "CONFIRMATION_REQUIRED", "请确认将此版本的完整 PDF 发送给 MinerU 解析"
        )
    if run and run.error in UNKNOWN and not data.confirm_risk:
        fail(409, "CONFIRM_RISK", "上次上传结果未知，请确认重复提交风险")
    if data.remember_parse and not permission:
        pref = parse_repo.preference(db, user.id) or add(db, Consent(owner_id=user.id))
        pref.grant_id = new_id()
        permission = pref.grant_id
    if not run:
        run = add(db, Run(version_id=version.id))
    elif not active:
        run.state = "polling" if run.batch_id else "queued"
        run.error = None
        run.polls = 0
        run.next_poll_at = now()
        run.ticket = None
    grant_id = None if data.approve_parse and not data.remember_parse else permission
    return run, grant_id


def summary_submit(db, user, vid, data, sid, key):
    from . import worker

    lock_owner(db, user.id)
    version = owned(db, user, PaperVersion, vid)
    _, profile = profile_for(db, user, data.profile_id, data.revision)
    active = repo.active_summaries(db, version.id)
    if active:
        op = active[0]
        if op.params.get("language") == data.language and op.profile_id == str(
            profile.id
        ):
            return {"operation_id": op.id, "state": op.state, "reused": True}
        fail(409, "BUSY", "这篇论文正在生成总结，请等待完成或取消后再试")
    if repo.risky_summary(db, version.id) and not data.confirm_risk:
        fail(409, "CONFIRM_RISK", "上次总结结果未知，重试可能重复计费，请确认后再试")
    run, grant_id = _prepare_parse(db, user, version, data)
    state = "ready" if run.state == "ready" else "waiting_parse"
    if not worker.slots.acquire(blocking=False):
        fail(429, "BUSY", "总结请求较多，请稍后再试")
    try:
        op = add(
            db,
            ShortOperation(
                owner_id=user.id,
                version_id=version.id,
                parse_id=run.id,
                kind="summary",
                state=state,
                params={"language": data.language},
                profile_id=profile.id,
                revision=profile.revision,
                grant_id=grant_id,
            ),
        )
        db.commit()
    except Exception:
        worker.slots.release()
        raise
    try:
        started = worker.launch(op.id, key, sid)
    except Exception:
        worker.slots.release()
        raise
    if not started:
        worker.slots.release()
    return {"operation_id": op.id, "state": state, "reused": False}


def authorize(db, user, op_id, data, sid, key):
    from . import worker

    op = repo.operation(db, user.id, op_id, lock=True)
    if not op:
        fail(404, "NOT_FOUND", "资源不存在")
    if op.kind != "summary":
        fail(422, "INVALID_OPERATION", "该操作无需授权模型")
    if op.state in ("succeeded", "cancelled"):
        fail(409, "OPERATION_STATE", "该操作已结束")
    if op.state == "failed":
        fail(409, "OPERATION_STATE", "该操作已失败，请重新发起")
    profile_for(db, user, data.profile_id, data.revision)
    if op.profile_id != str(data.profile_id) or op.revision != data.revision:
        fail(409, "STALE_PROFILE", "模型配置已变更，请重新发起总结")
    if not worker.slots.acquire(blocking=False):
        fail(429, "BUSY", "总结请求较多，请稍后再试")
    db.commit()
    try:
        started = worker.launch(op.id, key, sid)
    except Exception:
        worker.slots.release()
        raise
    if not started:
        worker.slots.release()
    return view_operation(db, op)


def cancel(db, user, op_id):
    op = repo.operation(db, user.id, op_id, lock=True)
    if not op:
        fail(404, "NOT_FOUND", "资源不存在")
    if op.kind != "summary":
        fail(422, "INVALID_OPERATION", "该操作不能取消")
    if op.state in ("waiting_parse", "ready", "running"):
        op.state = "cancelled"
        op.error_code = None
        op.lease_until = None
        db.commit()
    return view_operation(db, op)


def operation(db, user, op_id):
    op = repo.operation(db, user.id, op_id)
    if not op:
        fail(404, "NOT_FOUND", "资源不存在")
    return view_operation(db, op)


def _check_session(db, user, sid):
    if not active_session(db, {"sub": user.id, "sid": sid}):
        fail(409, "SESSION_EXPIRED", ERRORS["SESSION_EXPIRED"])


def ask(db, user, vid, data, key, sid):
    version = owned(db, user, PaperVersion, vid)
    history = chat.context(db, user, version.id, data)
    result = _answer_question(db, user, version, data, key, sid, history)
    if data.save_history or data.conversation_id:
        _check_session(db, user, sid)
        return chat.save(db, user, version.id, data, result)
    return result


def _answer_question(db, user, version, data, key, sid, history):
    question = data.question.strip()
    if not question:
        fail(422, "INVALID_QUESTION", "请输入问题")
    if data.mode in ("fulltext", "retrieval"):
        return _ask_fulltext(db, user, version, data, question, key, sid, history)
    if not data.selection:
        fail(422, "SELECTION_REQUIRED", "请先在原文中选中要提问的文字")
    text = data.selection.text.strip()
    if len(text) < 2:
        fail(422, "SELECTION_REQUIRED", "请先在原文中选中要提问的文字")
    _, profile = profile_for(db, user, data.profile_id, data.revision)
    run = repo.parse_run(db, version)
    matches = []
    if run and run.state == "ready":
        matches = locate(text, repo.paragraphs(db, run.id), data.selection.page_no)
    _check_session(db, user, sid)
    answer = invoke(
        db,
        profile,
        "ask",
        key,
        prompts.ask_prompt(text, chat.followup(question, history), data.language),
        2048,
    )
    cleaned, _ = prompts.sanitize(answer["answer"], {1})
    pairs = []
    if matches:
        for row, start, end, quote in matches:
            row_evidence = add(
                db,
                Evidence(
                    owner_id=user.id,
                    version_id=version.id,
                    parse_id=run.id,
                    paragraph_ordinal=row.ordinal,
                    page_no=row.page_no,
                    bbox=row.bbox,
                    section_path=row.section_path,
                    quote=quote,
                    start_char=start,
                    end_char=end,
                    kind="selection",
                ),
            )
            pairs.append({"ref": 1, "id": row_evidence.id})
    else:
        # 选段未必与解析文本逐字一致；此时保留选段起点页码，仍可跳到原页。
        row_evidence = add(
            db,
            Evidence(
                owner_id=user.id,
                version_id=version.id,
                quote=text,
                page_no=data.selection.page_no,
                kind="selection",
            ),
        )
        pairs.append({"ref": 1, "id": row_evidence.id})
    db.commit()
    return _ask_response(
        db, user, data, cleaned, bool(answer.get("sufficient", True)), pairs
    )


def _ask_fulltext(db, user, version, data, question, key, sid, history):
    """阅读器默认检索当前版本，兼容旧客户端的全文分块请求。"""
    _, profile = profile_for(db, user, data.profile_id, data.revision)
    run = repo.parse_run(db, version)
    if run is None or run.state in ("failed", "cancelled"):
        fail(409, "PARSE_REQUIRED", ERRORS["PARSE_REQUIRED"])
    if run.state != "ready":
        fail(409, "PARSE_PENDING", ERRORS["PARSE_PENDING"])
    if data.mode == "retrieval":
        return _ask_retrieved(db, user, version, run, data, question, key, sid, history)
    rows = repo.paragraphs(db, run.id)
    if not rows:
        fail(422, "NO_TEXT", "没有可用于问答的论文正文")
    try:
        chunks = prompts.summary_chunks(rows)
    except ValueError:
        fail(409, "TOO_LONG", "论文正文过长，暂时无法进行全文问答")

    partials = []
    for index, chunk in enumerate(chunks, 1):
        _check_session(db, user, sid)
        out = invoke(
            db,
            profile,
            "ask",
            key,
            prompts.fulltext_prompt(chunk, question, data.language, index, len(chunks)),
            2048,
        )
        if not out.get("sufficient", True):
            continue
        chunk_valid = {row.ordinal for row in chunk}
        cleaned, cited = prompts.sanitize(out["answer"], chunk_valid)
        used = {n for n in out.get("used", []) if n in chunk_valid}
        partials.append(
            {
                "answer": cleaned,
                "used": sorted(cited | used),
                "valid": chunk_valid,
            }
        )

    if not partials:
        return _ask_response(
            db,
            user,
            data,
            prompts.no_evidence(data.language),
            False,
            [],
        )

    if len(partials) == 1:
        part = partials[0]
        text, valid, used, sufficient = (
            part["answer"],
            part["valid"],
            part["used"],
            True,
        )
    else:
        _check_session(db, user, sid)
        out = invoke(
            db,
            profile,
            "ask",
            key,
            prompts.fulltext_merge_prompt(partials, question, data.language),
            4096,
        )
        # 合并阶段只看到了分块回答，只允许引用这些分块回答里出现过的编号。
        valid = {n for part in partials for n in part["used"]}
        text, _ = prompts.sanitize(out["answer"], valid)
        used = [n for n in out.get("used", []) if n in valid]
        sufficient = bool(out.get("sufficient", True))

    refs = prompts.order_refs(text, used, valid)
    paragraphs = {row.ordinal: row for chunk in chunks for row in chunk}
    return _save_answer(
        db, user, version, run, data, text, sufficient, refs, paragraphs
    )


def _ask_retrieved(db, user, version, run, data, question, key, sid, history):
    query = question
    if history and len(question) < 120:
        query += " " + history[-1]["question"][:180]
    batch, method, pieces = retrieve(db, user.id, version.id, query)

    def check_scope():
        _check_session(db, user, sid)
        if knowledge_repo.ready_run(db, user.id, version.id) != batch:
            fail(409, "INDEX_CHANGED", "论文版本或检索内容已变化，请重新打开论文。")

    check_scope()
    rows = [
        prompts.Passage(i, source, start, source.text[start:end])
        for i, (source, start, end) in enumerate(pieces, 1)
    ]
    text = (
        "The retrieved passages provide insufficient evidence."
        if data.language == "en"
        else "本次检索到的片段不足以回答这个问题。"
    )
    refs = []
    paragraphs = {row.ordinal: row for row in rows}
    if rows:
        _, profile = profile_for(db, user, data.profile_id, data.revision)
        out = invoke(
            db,
            profile,
            "ask",
            key,
            prompts.retrieval_prompt(
                rows, chat.followup(question, history), data.language
            ),
            2048,
        )
        check_scope()
        if out["sufficient"]:
            cleaned, _ = prompts.sanitize(out["answer"], paragraphs)
            refs = prompts.order_refs(cleaned, out["used"], paragraphs)
            if refs:
                text = cleaned
    result = _save_answer(
        db, user, version, run, data, text, bool(refs), refs, paragraphs
    )
    return dict(result, retrieval=method)


def _save_answer(db, user, version, run, data, text, sufficient, refs, paragraphs):
    pairs = []
    for ref in refs:
        row = paragraphs.get(ref)
        if not row:
            continue
        evidence = add(
            db,
            Evidence(
                owner_id=user.id,
                version_id=version.id,
                parse_id=run.id,
                **row.evidence_fields(),
                kind="fulltext",
            ),
        )
        pairs.append({"ref": ref, "id": evidence.id})
    db.commit()
    return _ask_response(db, user, data, text, sufficient, pairs)


def evidence(db, user, evidence_id):
    row = owned(db, user, Evidence, evidence_id)
    return {
        "id": row.id,
        "version_id": row.version_id,
        "page_no": row.page_no,
        "paragraph_ordinal": row.paragraph_ordinal,
        "section": row.section_path,
        "quote": row.quote,
        "bbox": row.bbox,
        "start_char": row.start_char,
        "end_char": row.end_char,
        "kind": row.kind,
    }
