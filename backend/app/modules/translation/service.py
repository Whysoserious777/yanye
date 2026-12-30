import hashlib
import re
from datetime import timedelta

from app.core.exceptions import fail
from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.repository import add, owned
from app.modules.llm.model import ModelProfile, Preview
from app.modules.llm.repository import consume
from app.modules.llm.service import preferences
from app.modules.parsing.visuals import crop
from app.modules.task.model import Job
from app.modules.task.service import view
from app.modules.user.service import lock_owner

from . import repository as repo
from .batch import schedule
from .model import Translation


def parts(row):
    # 超长段落优先按句末拆分，分片单独保存，重试时复用。
    text = row.text
    start = 0
    while len(text) - start > 2000:
        end = max(
            text.rfind(c, start + 900, start + 2000) for c in (". ", "。", "\n", " ")
        )
        end = end + 1 if end >= 0 else start + 2000
        if text[start:end].strip():
            yield text[start:end]
        start = end
    if text[start:].strip():
        yield text[start:]


def preserved(rows, visuals):
    # 标准文献表只保留标题与识别出的条目；作者简介等后续正文继续翻译。
    keep = {
        v["anchor"]: rows[v["anchor"] - 1].text
        for v in visuals
        if v.get("labelled") is False
    }
    recovered = {v["anchor"] for v in visuals if v["kind"] == "references"}
    inside = False
    for r in rows:
        title = r.text.strip()
        if re.fullmatch(
            r"(?:(?:[IVX]+|\d+)[.、]?\s*)?(?:references|bibliography|参考文献|参考资料)[:：]?",
            title,
            re.IGNORECASE,
        ):
            inside = r.ordinal not in recovered
            keep[r.ordinal] = "参考文献"
        elif inside:
            if (r.section_path and r.section_path.endswith(title[:160])) or re.match(
                r"^(?:appendix\b|appendices\b|附录|acknowledg(?:e)?ments?\b|author biographies\b)",
                title,
                re.IGNORECASE,
            ):
                inside = False
            elif re.match(r"^\s*(?:\[\d+\]|\d+\.)", title):
                # 旧解析没有 ref_text 标记，按编号识别条目，避免误保留后续作者简介。
                keep[r.ordinal] = r.text
    return keep


def read(db, user, vid, brief=False):
    title, rid, rows = repo.source(db, user, vid)
    jobs = repo.history(db, rid)
    saved = repo.results(db, rid)
    visuals = repo.visuals(db, rid)
    keep = preserved(rows, visuals)
    attached = {}
    for i, v in enumerate(visuals):
        if v["kind"] == "ref_text":
            continue
        attached.setdefault(v["anchor"], []).append(dict(**v, index=i))
    items = []
    count = 0
    for row in rows:
        strings = [saved.get((row.ordinal, i)) for i, _ in enumerate(parts(row))]
        ready = row.ordinal in keep or all(strings)
        count += int(ready)
        if not brief:
            items.append(
                {
                    "number": row.ordinal,
                    "page": row.page_no,
                    "section": row.section_path,
                    "heading": bool(
                        row.section_path and row.section_path.endswith(row.text[:160])
                    ),
                    "label": row.text[:52],
                    "text": keep.get(
                        row.ordinal, "".join(strings) if all(strings) else None
                    ),
                    "preserved": row.ordinal in keep,
                    "visuals": attached.get(row.ordinal, []),
                }
            )
    return {
        "title": title,
        "items": items,
        "total": len(rows),
        "completed": count,
        "jobs": [
            dict(**view(job), first=t.first, last=t.last)
            for job, t in jobs
            if job.state != "succeeded"
        ],
    }


def visual(db, user, vid, index):
    meta = repo.visual(db, user, vid, index)
    path = repo.original(db, user, vid)
    if not meta.get("page") or not meta["box"]:
        fail(404, "NO_VISUAL", "图表缺少定位信息，请查看原文")
    try:
        return crop(path, meta)
    except Exception:  # noqa: BLE001  单张图表不可用时保留正文
        fail(422, "INVALID_VISUAL", "图表渲染失败，请查看原文")


def original(db, user, vid):
    return repo.original(db, user, vid)


def profile_for(db, user, pid, revision):
    prefs = preferences(db, user)
    if prefs.bindings.get("translation", prefs.main_profile_id) != pid:
        fail(409, "STALE_PROFILE", "翻译模型已切换，请重新选择")
    profile = owned(db, user, ModelProfile, pid)
    if not profile.tested or profile.revision != revision:
        fail(409, "STALE_PROFILE", "请先重新测试翻译模型")
    return prefs, profile


def plan(db, user, vid, data):
    title, rid, rows = repo.source(db, user, vid)
    prefs, profile = profile_for(db, user, data.profile_id, data.revision)
    if not data.first <= data.last <= len(rows):
        fail(422, "INVALID_RANGE", "请检查段落范围")
    old = None
    history = repo.history(db, rid)
    for job, t in history:
        if job.state == "running":
            fail(409, "BUSY", "这篇论文正在翻译，请稍后查看进度")
        if (t.first, t.last) == (data.first, data.last):
            old = job
    saved = repo.results(db, rid)
    keep = preserved(rows, repo.visuals(db, rid))
    pending = [
        (r.ordinal, i, text)
        for r in rows[data.first - 1 : data.last]
        if r.ordinal not in keep
        for i, text in enumerate(parts(r))
        if (r.ordinal, i) not in saved
    ]
    if not pending:
        fail(409, "READY", "该范围已有译文，请刷新查看")
    full = data.first == 1 and data.last == len(rows)
    risk = any(
        j.state in ("cancelled", "failed")
        and t.first <= data.last
        and data.first <= t.last
        for j, t in history
    )
    batches = schedule(
        pending,
        rows,
        data.context_limit,
        data.output_limit,
        any(
            j.error_code in ("OUTPUT_TRUNCATED", "INVALID_SEGMENTS", "TIMEOUT")
            and t.first <= data.last
            and data.first <= t.last
            for j, t in history
        ),
    )
    inputs = sum(b.inputs for b in batches)
    outputs = sum(b.outputs for b in batches)
    confirm = (
        risk
        or (prefs.fee_mode == "default" and full)
        or (prefs.fee_mode == "custom" and inputs + outputs > prefs.threshold)
    )
    digest = hashlib.sha256(
        str(
            (
                rid,
                data.first,
                data.last,
                profile.id,
                profile.revision,
                prefs.model_dump_json(),
                batches,
                data.context_limit,
                data.output_limit,
                risk,
                old.attempt if old else 0,
            )
        ).encode()
    ).hexdigest()
    info = {
        "input_tokens": inputs,
        "output_tokens": outputs,
        "calls": len(batches),
        "requires_confirmation": confirm,
        "risk": risk,
    }
    return digest, info, old, full, title, rid, batches, profile


def preview(db, user, vid, data):
    digest, info, *_ = plan(db, user, vid, data)
    row = add(
        db,
        Preview(
            owner_id=user.id, digest=digest, expires_at=now() + timedelta(minutes=10)
        ),
    )
    db.commit()
    return dict(**info, preview_id=row.id)


def start(db, user, vid, data):
    lock_owner(db, user.id)
    digest, info, job, full, title, rid, batches, profile = plan(db, user, vid, data)
    if info["requires_confirmation"] and not data.confirmed:
        fail(409, "CONFIRM_REQUIRED", "请先确认调用费用")
    if consume(db, user, data, digest).rowcount != 1:
        fail(409, "STALE_PREVIEW", "费用预览已失效，请刷新")
    if not job:
        job = add(
            db,
            Job(
                owner_id=user.id,
                kind="translate" if full else "excerpt",
                scenario=title[:24],
                idempotency_key=new_id(),
                payload_digest=digest,
            ),
        )
        tr = add(
            db,
            Translation(
                job_id=job.id,
                parse_id=rid,
                version_id=str(vid),
                first=data.first,
                last=data.last,
                profile_id=profile.id,
                revision=profile.revision,
            ),
        )
    else:
        tr = job.translation
        tr.profile_id = profile.id
        tr.revision = profile.revision
    job.attempt += 1
    job.state = "running"
    job.error_code = job.cancel_reason = None
    job.unread = False
    job.completed = (
        data.last - data.first + 1 - len({n for b in batches for n, _, _ in b.items})
    )
    job.lease_until = now() + timedelta(minutes=3)
    db.commit()
    return job.id, job.attempt, batches
