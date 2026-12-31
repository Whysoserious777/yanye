import hashlib
from copy import deepcopy
from datetime import timedelta

from app.core.exceptions import fail
from app.infrastructure.database.base import new_id, now
from app.infrastructure.database.repository import add, owned
from app.modules.llm.model import ModelProfile, Preview
from app.modules.llm.repository import consume
from app.modules.llm.service import invoke, preferences
from app.modules.paper.model import Paper, PaperVersion
from app.modules.parsing import repository as parsing
from app.modules.parsing.schema import Approval
from app.modules.parsing.service import prepare
from app.modules.project.model import Project
from app.modules.reading import prompts
from app.modules.reading import repository as reading
from app.modules.task.model import Job, Step
from app.modules.task.service import view
from app.modules.user.service import lock_owner

from . import logic
from . import repository as repo


def history(db, user, project):
    owned(db, user, Project, project)
    return [
        dict(view(j), result=j.research) for j in repo.history(db, user, str(project))
    ]


def model(db, user, role):
    settings = preferences(db, user)
    pid = settings.bindings.get(role, settings.main_profile_id)
    if not pid:
        fail(409, "NO_MODEL", "请先配置模型")
    p = owned(db, user, ModelProfile, pid)
    if not p.tested:
        fail(409, "STALE_PROFILE", "请先测试模型")
    return settings, p


def check(ok):
    if not ok:
        fail(409, "INVALID_SCOPE", "请检查课题、所选论文、方向和任务状态")


def plan(db, user, r):
    project = str(r.project_id)
    owned(db, user, Project, project)
    versions = list(map(str, r.versions))
    kind = r.kind
    check(
        bool(versions) == (kind in ("compare", "papers"))
        and len(set(versions)) == len(versions)
    )
    source = None
    if kind == "compare":
        check(
            not r.source
            and len(versions) >= 2
            and r.question
            and r.dimensions
            and len(set(r.dimensions)) == len(r.dimensions)
        )
        data = {
            "question": r.question,
            "dimensions": r.dimensions,
            "papers": [],
            "ideas": [],
        }
    else:
        check(r.source)
        source = owned(db, user, Job, r.source)
        if r.preview_id:
            source = repo.current(db, source.id)
        check(
            source.project_id == project
            and source.kind
            == ("refine" if kind in ("resume", "critique", "revision") else "compare")
        )
        data = deepcopy(source.research)
        if kind in ("ideas", "refine"):
            check(
                source.state in ("succeeded", "partial_success") and data.get("summary")
            )
            if kind == "refine":
                idea = next(
                    (i for i in data["ideas"] if i["id"] == str(r.idea_id)), None
                )
                check(idea and not idea.get("job") and r.proposal and r.query)
                data = {
                    "idea_id": idea["id"],
                    "source": source.id,
                    "proposal": r.proposal,
                    "query": r.query,
                    "conditions": idea["conditions"],
                    "original": idea,
                }
        elif source.kind == "refine":
            check(source.state in ("waiting", "failed", "cancelled"))
            found = any(
                s["status"] == "ok" for s in data.get("search", {}).get("statuses", [])
            )
            # 只允许显式请求当前步骤，旧客户端重试不能触发付费调用。
            check(not data.get("revision"))
            expected = (
                "resume"
                if not found
                else "revision"
                if data.get("critique")
                else "critique"
            )
            check(kind == expected)
        else:
            check(source.state in ("failed", "partial_success"))
            if kind == "papers":
                check(
                    set(versions)
                    <= {p["id"] for p in data["papers"] if "cells" not in p}
                )
            if kind == "summary":
                check(
                    data.get("summary_error")
                    and sum("cells" in p for p in data["papers"]) >= 2
                )
    if r.search_only:
        digest = hashlib.sha256(
            logic.encode(
                [
                    r.model_dump(
                        mode="json",
                        exclude={"preview_id", "confirmed", "approve", "confirm_risk"},
                    ),
                    data,
                    source.attempt,
                ]
            ).encode()
        ).hexdigest()
        return (
            data,
            source,
            None,
            digest,
            {
                "calls": 0,
                "estimated_tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "requires_confirmation": False,
                "pending": [],
            },
        )
    settings, profile = model(
        db, user, "reader" if kind in ("compare", "summary", "papers") else "innovation"
    )
    pending = []
    uploads = []
    risk = kind in ("critique", "revision") and source.state in ("failed", "cancelled")
    seen = set()
    cost = 0
    calls = 1
    for vid in versions:
        v = owned(db, user, PaperVersion, vid)
        check(v.paper_id not in seen and repo.linked(db, user, project, v.paper_id))
        seen.add(v.paper_id)
        if kind == "compare":
            data["papers"].append(
                {
                    "id": vid,
                    "paper": v.paper_id,
                    "title": owned(db, user, Paper, v.paper_id).title,
                    "version": v.version_no,
                }
            )
        run = parsing.find(db, v)
        if run and run.state == "ready":
            try:
                chunks = prompts.summary_chunks(reading.paragraphs(db, run.id))
            except ValueError:
                # 超长论文在抽取步骤单独标记失败，其他论文仍可参与。
                chunks = []
            calls += len(chunks)
            cost += sum(prompts.estimate(prompts.numbered(c)) + 1500 for c in chunks)
        else:
            pending.append(vid)
            uploads.append(f"V{v.version_no} · {v.filename}")
            risk = risk or bool(run and run.error in ("INTERRUPTED", "OUTCOME_UNKNOWN"))
            calls += 12
            cost += 12 * 25500
    if kind in ("critique", "revision"):
        cost = prompts.estimate(logic.evaluation_prompt(data, kind))
    elif kind == "ideas":
        prompt, _ = logic.candidate_prompt(
            data, r.question or data["question"], r.conditions
        )
        cost = prompts.estimate(prompt)
    else:
        cost += 2000 + min(44000, len(data["papers"]) * len(data["dimensions"]) * 1000)
    total = cost + 4096 * calls
    digest = hashlib.sha256(
        logic.encode(
            [
                r.model_dump(
                    mode="json",
                    exclude={"preview_id", "confirmed", "approve", "confirm_risk"},
                ),
                settings.model_dump(mode="json"),
                profile.id,
                profile.revision,
                source.attempt if source else None,
                pending,
                uploads,
                risk,
                total,
                data,
            ]
        ).encode()
    ).hexdigest()
    info = {
        "input_tokens": cost,
        "output_tokens": 4096 * calls,
        "estimated_tokens": total,
        "calls": calls,
        "pending": pending,
        "uploads": uploads,
        "risk": risk,
        "profile_id": profile.id,
        "revision": profile.revision,
        "requires_confirmation": settings.fee_mode == "default"
        or settings.fee_mode == "custom"
        and total > settings.threshold,
    }
    return data, source, profile, digest, info


def preview(db, user, r):
    *_, digest, info = plan(db, user, r)
    row = add(
        db,
        Preview(
            owner_id=user.id, digest=digest, expires_at=now() + timedelta(minutes=10)
        ),
    )
    db.commit()
    return dict(info, preview_id=row.id)


def start(db, user, r, key, sid):
    from . import worker

    lock_owner(db, user.id)
    check(r.preview_id)
    old = parsing.previous(db, user.id, r.preview_id)
    if old:
        check(old.project_id == str(r.project_id))
        return view(old)
    data, source, profile, digest, info = plan(db, user, r)
    if (
        info["requires_confirmation"]
        and not r.confirmed
        or info["pending"]
        and not r.approve
    ):
        fail(409, "CONFIRMATION_REQUIRED", "请确认费用和 PDF 解析授权")
    if (r.kind in ("papers", "summary") or info.get("risk")) and not r.confirm_risk:
        fail(409, "CONFIRM_RISK", "重试可能重复计费，请确认")
    if consume(db, user, r, digest).rowcount != 1:
        fail(409, "STALE_PREVIEW", "预览已失效，请重新预览")
    if r.kind == "ideas":
        attempt = source.attempt
        db.commit()
        try:
            results = logic.candidates(
                lambda op, p: invoke(db, profile, op, key, p, 4096),
                data,
                r.question or data["question"],
                r.conditions,
            )
        except (ValueError, TypeError, KeyError, AttributeError):
            fail(502, "INVALID_RESULT", "候选方向格式不正确")
        job = repo.current(db, source.id)
        check(job.attempt == attempt and job.state in ("partial_success", "succeeded"))
        updated = deepcopy(job.research)
        updated["ideas"].extend(
            dict(
                i,
                id=new_id(),
                conditions=r.conditions,
                question=r.question or data["question"],
            )
            for i in results
        )
        job.research = updated
        db.commit()
        return view(job)
    if r.kind in ("compare", "refine"):
        job = add(
            db,
            Job(
                kind=r.kind,
                owner_id=user.id,
                project_id=str(r.project_id),
                scenario=(r.proposal or r.question)[:24],
                idempotency_key=str(r.preview_id),
                payload_digest=digest,
            ),
        )
        for n in range(len(data["papers"]) + 1 if r.kind == "compare" else 3):
            add(db, Step(job_id=job.id, step_key=n, state="pending"))
        if source:
            updated = deepcopy(source.research)
            next(i for i in updated["ideas"] if i["id"] == str(r.idea_id))["job"] = (
                job.id
            )
            source.research = updated
    else:
        job = source
    data["pending"] = list(map(str, r.versions))
    data["waiters"] = {}
    for vid in info["pending"]:
        v = owned(db, user, PaperVersion, vid)
        run = parsing.find(db, v, True)
        if run and run.state == "ready":
            continue
        run, _ = prepare(
            db, user, v, run, Approval(approve=True, confirm_risk=r.confirm_risk)
        )
        child = add(
            db,
            Job(
                owner_id=user.id,
                kind="research_parse",
                scenario="课题解析",
                idempotency_key=new_id(),
                payload_digest=digest,
            ),
        )
        parsing.link(db, child, run, None)
        data["waiters"][vid] = child.id
    job.research = data
    job.attempt += 1
    job.state = "running"
    job.wait_reason = None
    job.cancel_reason = None
    job.error_code = None
    job.unread = False
    job.lease_until = worker.lease()
    db.commit()
    worker.launch(
        job.id,
        job.attempt,
        user.id,
        sid,
        profile.id if profile else None,
        profile.revision if profile else None,
        key,
        r.kind,
    )
    return view(job)


def choose(db, user, jid, version):
    job = owned(db, user, Job, jid)
    check(job.kind == "refine" and job.state == "succeeded")
    job.research = dict(job.research, choice=version)
    db.commit()
    return view(job)
