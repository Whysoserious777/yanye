import json
from threading import BoundedSemaphore
from types import SimpleNamespace

import pytest
from test_parsing import due, start
from test_stage_one import signup, success


def setup_model(api, auth, monkeypatch, answer):
    """创建并测试模型配置，用可记录提示词的模拟对话替代真实调用。"""
    from app.modules.llm import gateway

    calls = []

    def chat(**args):
        prompt = args["messages"][0]["content"]
        calls.append(prompt)
        if prompt == "Reply with OK.":
            return gateway.ChatResult("OK", "stop", 1, 1, 2)
        if args.get("translation"):
            raise AssertionError("阅读助手不应触发翻译调用")
        text = answer(prompt) if callable(answer) else answer
        return gateway.ChatResult(text, "stop", 5, 5, 10)

    monkeypatch.setattr(gateway, "chat", chat)
    key = {**auth, "X-Model-Key": "demo-only-private"}
    profile = success(
        api.post(
            "models",
            headers=auth,
            json={
                "name": "阅读",
                "model": "mock",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
            },
        )
    )
    pid = profile["id"]
    success(api.post("models/" + pid + "/test", headers=key, json={"revision": 1}))
    success(api.put("models/settings", headers=auth, json={"main_profile_id": pid}))
    return key, pid, calls


def queue_pool(monkeypatch):
    """将后台线程改为可手动执行，并隔离名额计数，避免测试之间互相影响。"""
    from app.modules.reading import worker

    queue = []
    monkeypatch.setattr(
        worker.pool, "submit", lambda fn, *args: queue.append(lambda: fn(*args))
    )
    monkeypatch.setattr(worker, "slots", BoundedSemaphore(4))
    monkeypatch.setattr(worker, "active_ops", set())
    return queue


def parse_ready(api, auth, path, sent):
    from app.modules.parsing.worker import tick

    job = success(start(api, auth, path, approve=True))["id"]
    assert tick()
    due()
    assert tick()
    assert success(api.get(path, headers=auth))["state"] == "ready"
    assert len(sent) == 1
    return job


def summary(api, key, url, pid, **extra):
    return api.post(url, headers=key, json={"profile_id": pid, "revision": 1, **extra})


def test_summary_waits_for_parse_without_task_entry(api, paper, monkeypatch):
    from app.modules.parsing.worker import tick

    auth, create, sent = paper
    path = create("summary")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, calls = setup_model(
        api, auth, monkeypatch, '{"answer":"本文研究联邦学习。[1]","used":[1]}'
    )
    queue = queue_pool(monkeypatch)
    assert success(api.get("jobs", headers=auth))["items"] == []

    denied = summary(api, key, url, pid)
    assert denied.status_code == 409
    assert denied.json()["code"] == "CONFIRMATION_REQUIRED"
    assert sent == [] and queue == []

    accepted = success(summary(api, key, url, pid, approve_parse=True))
    assert accepted["state"] == "waiting_parse"
    op_id = accepted["operation_id"]
    view = success(api.get("operations/" + op_id, headers=auth))
    assert view["state"] == "waiting_parse"
    assert view["parse"]["state"] == "queued" and view["result"] is None
    # 内部解析不创建任务中心条目。
    assert success(api.get("jobs", headers=auth))["items"] == []

    assert tick()
    due()
    assert tick()
    view = success(api.get("operations/" + op_id, headers=auth))
    assert view["state"] == "ready" and view["parse"]["state"] == "ready"
    assert len(queue) == 1
    queue.pop(0)()

    view = success(api.get("operations/" + op_id, headers=auth))
    assert view["state"] == "succeeded"
    result = view["result"]
    assert result["summary"] == "本文研究联邦学习。[1]"
    assert result["language"] == "zh"
    [evidence] = result["evidence"]
    assert evidence["ref"] == 1 and evidence["page_no"] == 1
    assert evidence["paragraph_ordinal"] == 1 and evidence["quote"] == "摘要"
    assert evidence["bbox"] == [1, 2, 30, 50]
    assert "[1] 摘要" in calls[-1] and "[2] 双栏正文" in calls[-1]

    state = success(api.get(url, headers=auth))
    assert state["summary"]["summary"] == "本文研究联邦学习。[1]"
    assert state["active"] is None
    detail = success(api.get("evidence/" + evidence["id"], headers=auth))
    assert detail["page_no"] == 1 and detail["quote"] == "摘要"
    assert detail["start_char"] == 0 and detail["end_char"] == 2

    other = signup(api, "readingOther")
    assert api.get(url, headers=other).status_code == 404
    assert api.get("operations/" + op_id, headers=other).status_code == 404
    assert api.get("evidence/" + evidence["id"], headers=other).status_code == 404
    assert success(api.get("jobs", headers=auth))["items"] == []


def test_summary_reuses_parse_cancels_and_requires_risk_confirmation(
    api, paper, monkeypatch
):
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Run
    from app.modules.reading.model import ShortOperation

    auth, create, sent = paper
    path = create("ready")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, calls = setup_model(
        api, auth, monkeypatch, '{"answer":"总结[2]","used":[2]}'
    )
    job = parse_ready(api, auth, path, sent)
    queue = queue_pool(monkeypatch)

    first = success(summary(api, key, url, pid))
    assert first["state"] == "ready" and len(queue) == 1
    queue.pop(0)()
    view = success(api.get("operations/" + first["operation_id"], headers=auth))
    assert view["state"] == "succeeded"
    assert view["result"]["evidence"][0]["page_no"] == 2
    assert len(sent) == 1

    second = success(summary(api, key, url, pid, language="en"))
    assert second["state"] == "ready" and not second["reused"]
    queue.pop(0)()
    view = success(api.get("operations/" + second["operation_id"], headers=auth))
    assert view["state"] == "succeeded" and view["result"]["language"] == "en"
    assert len(sent) == 1
    jobs = success(api.get("jobs", headers=auth))["items"]
    assert [item["id"] for item in jobs] == [job]
    with Sessions() as db:
        assert db.query(Run).filter_by(version_id=vid).count() == 1

    third = success(summary(api, key, url, pid))
    same = success(summary(api, key, url, pid))
    assert same["reused"] and same["operation_id"] == third["operation_id"]
    assert len(queue) == 1
    success(api.post("operations/" + third["operation_id"] + "/cancel", headers=auth))
    before = len(calls)
    queue.pop(0)()
    assert len(calls) == before
    view = success(api.get("operations/" + third["operation_id"], headers=auth))
    assert view["state"] == "cancelled"

    # 模拟中断：已发出的模型请求可能已计费，重试前必须显式确认。
    with Sessions.begin() as db:
        op = db.get(ShortOperation, third["operation_id"])
        op.state = "failed"
        op.error_code = "INTERRUPTED"
        op.lease_until = None
    risk = summary(api, key, url, pid)
    assert risk.status_code == 409 and risk.json()["code"] == "CONFIRM_RISK"
    retry = success(summary(api, key, url, pid, confirm_risk=True))
    queue.pop(0)()
    view = success(api.get("operations/" + retry["operation_id"], headers=auth))
    assert view["state"] == "succeeded"


def test_cancel_before_parse_upload(api, paper, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Run
    from app.modules.parsing.worker import tick

    auth, create, sent = paper
    path = create("cancel")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, calls = setup_model(api, auth, monkeypatch, '{"answer":"总结","used":[]}')
    queue = queue_pool(monkeypatch)
    op = success(summary(api, key, url, pid, approve_parse=True))
    assert op["state"] == "waiting_parse"
    success(api.post("operations/" + op["operation_id"] + "/cancel", headers=auth))
    assert not tick()
    assert sent == []
    assert len(queue) == 1
    before = len(calls)
    queue.pop(0)()
    assert len(calls) == before
    with Sessions() as db:
        run = db.query(Run).filter_by(version_id=vid).one()
        assert run.state == "cancelled"
    view = success(api.get("operations/" + op["operation_id"], headers=auth))
    assert view["state"] == "cancelled"
    assert success(api.get("jobs", headers=auth))["items"] == []


def test_summary_resume_after_process_restart(api, paper, monkeypatch):
    from app.modules.reading import worker

    auth, create, sent = paper
    path = create("resume")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, _ = setup_model(
        api, auth, monkeypatch, '{"answer":"恢复后的总结 [2]","used":[2]}'
    )
    parse_ready(api, auth, path, sent)
    queue = queue_pool(monkeypatch)
    submitted = success(summary(api, key, url, pid))
    op_id = submitted["operation_id"]
    assert submitted["state"] == "ready" and len(queue) == 1

    # 模拟 API 重启：原线程和内存中的授权都不存在，但操作仍在数据库等待。
    with worker.lock:
        worker.active_ops.clear()
    resumed = api.post(
        "operations/" + op_id + "/authorize-models",
        headers=key,
        json={"profile_id": pid, "revision": 1},
    )
    assert resumed.status_code == 200, resumed.text
    assert resumed.json()["state"] == "ready"
    assert len(queue) == 2
    queue[1]()
    view = success(api.get("operations/" + op_id, headers=auth))
    assert view["state"] == "succeeded"
    assert view["result"]["summary"].startswith("恢复后的总结")
    done = api.post(
        "operations/" + op_id + "/authorize-models",
        headers=key,
        json={"profile_id": pid, "revision": 1},
    )
    assert done.status_code == 409 and done.json()["code"] == "OPERATION_STATE"


def test_summary_long_paper_merges_chunks(api, paper, monkeypatch):
    from app.modules.reading import prompts

    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 12)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 3)

    def answer(prompt):
        if "部分的分段摘要" in prompt:
            return json.dumps(
                {"answer": "合并后的总结 [1][2]", "used": [1, 2]}, ensure_ascii=False
            )
        assert "本部分" in prompt
        return json.dumps({"answer": "分片摘要 [2]", "used": [2]}, ensure_ascii=False)

    auth, create, sent = paper
    path = create("chunks")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, calls = setup_model(api, auth, monkeypatch, answer)
    parse_ready(api, auth, path, sent)
    queue = queue_pool(monkeypatch)
    submitted = success(summary(api, key, url, pid))
    queue[0]()
    view = success(api.get("operations/" + submitted["operation_id"], headers=auth))
    assert view["state"] == "succeeded"
    # 第 1 段真实存在，但分片没有引用它，合并时也不能补造引用。
    assert view["result"]["summary"] == "合并后的总结 〔待补证据〕[2]"
    assert [(e["ref"], e["page_no"]) for e in view["result"]["evidence"]] == [
        (2, 2),
    ]
    summary_prompts = [text for text in calls if "本部分" in text]
    assert len(summary_prompts) == 3
    assert sum("部分的分段摘要" in text for text in calls) == 1


def test_delete_paper_cleans_reading_data(api, paper, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.reading.model import Evidence, ShortOperation

    auth, create, sent = paper
    path = create("reading-delete")
    vid = path.split("/")[1]
    url = f"versions/{vid}/summary"
    key, pid, _ = setup_model(
        api, auth, monkeypatch, '{"answer":"总结 [1]","used":[1]}'
    )
    parse_ready(api, auth, path, sent)
    queue = queue_pool(monkeypatch)
    done = success(summary(api, key, url, pid))
    queue[0]()
    assert (
        success(api.get("operations/" + done["operation_id"], headers=auth))["state"]
        == "succeeded"
    )
    paper_id = success(api.get("papers", headers=auth))["items"][0]["id"]
    success(api.delete("papers/" + paper_id, headers=auth))
    assert api.get(url, headers=auth).status_code == 404
    with Sessions() as db:
        assert db.query(ShortOperation).filter_by(version_id=vid).count() == 0
        assert db.query(Evidence).filter_by(version_id=vid).count() == 0


def test_selection_ask_uses_only_selection(api, paper, monkeypatch):
    auth, create, sent = paper
    path = create("ask")
    vid = path.split("/")[1]
    ask_url = f"versions/{vid}/ask"
    parse_ready(api, auth, path, sent)
    replies = [
        json.dumps(
            {"answer": "选段说明双栏正文。[1]", "sufficient": True, "used": [1]},
            ensure_ascii=False,
        ),
        json.dumps(
            {"answer": "结论[9]", "sufficient": True, "used": [9]},
            ensure_ascii=False,
        ),
        json.dumps(
            {"answer": "仅依据所选片段无法回答。", "sufficient": False, "used": []},
            ensure_ascii=False,
        ),
        json.dumps(
            {"answer": "依据选段回答。[1]", "sufficient": True, "used": [1]},
            ensure_ascii=False,
        ),
        json.dumps(
            {"answer": "两段都相关。[1]", "sufficient": True, "used": [1]},
            ensure_ascii=False,
        ),
    ]

    def answer(prompt):
        assert "仅依据这个选段" in prompt
        return replies.pop(0)

    key, pid, calls = setup_model(api, auth, monkeypatch, answer)

    def ask(**extra):
        return api.post(
            ask_url,
            headers=key,
            json={"profile_id": pid, "revision": 1, **extra},
        )

    selection = {"text": "双栏正文", "page_no": 2}
    res = success(ask(question="这一段讲了什么？", selection=selection))
    assert res["sufficient"] is True and res["mode"] == "selection"
    assert res["answer"] == "选段说明双栏正文。[1]"
    [evidence] = res["evidence"]
    assert evidence["page_no"] == 2 and evidence["paragraph_ordinal"] == 2
    assert evidence["quote"] == "双栏正文"
    prompt = calls[-1]
    assert "双栏正文" in prompt
    assert "摘要" not in prompt and "无页码" not in prompt

    res = success(ask(question="还有其他结论吗？", selection=selection))
    assert res["answer"] == "结论〔待补证据〕"
    assert [item["ref"] for item in res["evidence"]] == [1]

    res = success(ask(question="实验准确率是多少？", selection=selection))
    assert res["sufficient"] is False and "无法回答" in res["answer"]
    assert res["evidence"]

    res = success(
        ask(
            question="第 2 页还说了什么？",
            selection={"text": "选段外层的原文", "page_no": 2},
        )
    )
    [fallback] = res["evidence"]
    assert fallback["page_no"] == 2 and fallback["paragraph_ordinal"] is None
    assert fallback["quote"] == "选段外层的原文"

    res = success(
        ask(
            question="摘要和双栏正文有什么关系？",
            selection={"text": "摘要 双栏正文", "page_no": 1},
        )
    )
    assert [
        (item["paragraph_ordinal"], item["page_no"]) for item in res["evidence"]
    ] == [(1, 1), (2, 2)]

    jobs = success(api.get("jobs", headers=auth))["items"]
    assert len(jobs) == 1
    other = signup(api, "askOther")
    foreign = api.post(
        ask_url,
        headers={**other, "X-Model-Key": "demo-only-private"},
        json={
            "profile_id": pid,
            "revision": 1,
            "question": "？",
            "selection": selection,
        },
    )
    assert foreign.status_code == 404
    assert api.get("evidence/" + evidence["id"], headers=other).status_code == 404


def test_fulltext_ask_requires_parse_and_merges_chunks(api, paper, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.reading import prompts
    from app.modules.reading.model import Evidence

    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 12)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 3)
    auth, create, sent = paper
    path = create("fulltext")
    vid = path.split("/")[1]
    ask_url = f"versions/{vid}/ask"

    def answer(prompt):
        if "从论文不同部分得到的回答" in prompt:
            assert "摘要与第三段" not in prompt
            return json.dumps(
                {
                    "answer": "摘要与第三段共同说明。[1][3][9]",
                    "sufficient": True,
                    "used": [1, 3, 9],
                },
                ensure_ascii=False,
            )
        assert "请仅依据下面给出的论文原文回答用户的问题" in prompt
        if "论文原文（第 1/3 部分）" in prompt:
            assert "摘要" in prompt
            assert "双栏正文" not in prompt and "无页码" not in prompt
            return json.dumps(
                {"answer": "本部分给出摘要。[1]", "sufficient": True, "used": [1]},
                ensure_ascii=False,
            )
        if "论文原文（第 2/3 部分）" in prompt:
            assert "双栏正文" in prompt
            assert "摘要" not in prompt and "无页码" not in prompt
            return json.dumps(
                {"answer": "本部分未找到依据。", "sufficient": False, "used": []},
                ensure_ascii=False,
            )
        assert "论文原文（第 3/3 部分）" in prompt and "无页码" in prompt
        assert "摘要" not in prompt and "双栏正文" not in prompt
        return json.dumps(
            {"answer": "第三段没有页码。[3]", "sufficient": True, "used": [3]},
            ensure_ascii=False,
        )

    key, pid, calls = setup_model(api, auth, monkeypatch, answer)
    body = {
        "profile_id": pid,
        "revision": 1,
        "mode": "fulltext",
        "question": "论文的主要结论是什么？",
    }
    before = len(calls)
    pending = api.post(ask_url, headers=key, json=body)
    assert pending.status_code == 409
    assert pending.json()["code"] == "PARSE_REQUIRED"
    assert len(calls) == before
    assert success(api.get("jobs", headers=auth))["items"] == []

    job = parse_ready(api, auth, path, sent)
    res = success(api.post(ask_url, headers=key, json=body))
    assert res["mode"] == "fulltext" and res["sufficient"] is True
    assert res["answer"] == "摘要与第三段共同说明。[1][3]〔待补证据〕"
    assert [e["ref"] for e in res["evidence"]] == [1, 3]
    assert [(e["paragraph_ordinal"], e["page_no"]) for e in res["evidence"]] == [
        (1, 1),
        (3, None),
    ]
    assert res["evidence"][0]["quote"] == "摘要"
    chunk_prompts = [p for p in calls if "论文原文（第 " in p]
    merge_prompts = [p for p in calls if "从论文不同部分得到的回答" in p]
    assert len(chunk_prompts) == 3 and len(merge_prompts) == 1
    assert all("论文的主要结论是什么？" in p for p in chunk_prompts + merge_prompts)
    assert "仅依据这个选段" not in merge_prompts[0]
    with Sessions() as db:
        rows = db.query(Evidence).filter_by(version_id=vid).all()
        assert {row.kind for row in rows} == {"fulltext"}
        assert {row.paragraph_ordinal for row in rows} == {1, 3}
    assert [item["id"] for item in success(api.get("jobs", headers=auth))["items"]] == [
        job
    ]
    assert len(sent) == 1


def test_fulltext_ask_insufficient_and_too_long(api, paper, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.reading import prompts
    from app.modules.reading.model import Evidence

    auth, create, sent = paper
    path = create("fulltext-insufficient")
    vid = path.split("/")[1]
    ask_url = f"versions/{vid}/ask"
    parse_ready(api, auth, path, sent)

    def answer(prompt):
        assert "下面是这篇论文已解析的完整正文。" in prompt
        assert all(word in prompt for word in ("摘要", "双栏正文", "无页码"))
        return json.dumps(
            {"answer": "本部分未找到依据。", "sufficient": False, "used": []},
            ensure_ascii=False,
        )

    key, pid, calls = setup_model(api, auth, monkeypatch, answer)
    body = {
        "profile_id": pid,
        "revision": 1,
        "mode": "fulltext",
        "question": "论文用了什么数据集？",
    }
    res = success(api.post(ask_url, headers=key, json=body))
    assert res["mode"] == "fulltext" and res["sufficient"] is False
    assert res["answer"] == "在论文全文中未找到足以回答该问题的依据。"
    assert res["evidence"] == []
    assert len(calls) == 2
    with Sessions() as db:
        assert db.query(Evidence).filter_by(version_id=vid).count() == 0

    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 12)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 1)
    before = len(calls)
    too_long = api.post(ask_url, headers=key, json=body)
    assert too_long.status_code == 409
    assert too_long.json()["code"] == "TOO_LONG"
    assert len(calls) == before


def test_reading_prompts_and_locate(monkeypatch):
    from app.modules.reading import prompts
    from app.modules.reading.locate import locate

    cleaned, cited = prompts.sanitize("见 [1] 与 [9]", {1})
    assert cleaned == "见 [1] 与 〔待补证据〕" and cited == {1}
    assert prompts.order_refs(cleaned, [2, 99], {1, 2}) == [1, 2]
    assert prompts.sanitize("没有引用", {1}) == ("没有引用", set())

    rows = [
        SimpleNamespace(ordinal=1, text="Alpha beta\n gamma"),
        SimpleNamespace(ordinal=2, text="Delta epsilon"),
    ]
    found = locate("beta gamma Delta", rows)
    assert [(row.ordinal, start, end, quote) for row, start, end, quote in found] == [
        (1, 6, 17, "beta\n gamma"),
        (2, 0, 5, "Delta"),
    ]
    assert locate("   \n ", rows) == []
    assert locate("不存在的内容", rows) == []

    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 30)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 2)
    large = [SimpleNamespace(ordinal=i, text="x" * 60) for i in range(1, 4)]
    with pytest.raises(ValueError, match="TOO_LONG"):
        prompts.summary_chunks(large)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 3)
    assert len(prompts.summary_chunks(large)) == 3


def test_summary_remember_revoke_and_renew(api, paper, monkeypatch):
    from app.modules.parsing.worker import tick

    auth, create, sent = paper
    key, pid, _ = setup_model(api, auth, monkeypatch, '{"answer":"摘要 [1]"}')
    queue = queue_pool(monkeypatch)
    first, second, third = [
        create(tag).replace("/parse", "/summary")
        for tag in ("grant1", "grant2", "grant3")
    ]
    approve = {"approve_parse": True, "remember_parse": True}
    for url, options in ((first, approve), (second, {})):
        success(summary(api, key, url, pid, **options))
        assert tick()
        due()
        assert tick()
        queue.pop(0)()
    assert len(sent) == 2
    pending = success(summary(api, key, third, pid))
    success(api.post("me/mineru/revoke", headers=auth))
    tick()
    queue.pop(0)()
    state = success(api.get("operations/" + pending["operation_id"], headers=auth))
    assert state["state"] == "failed" and state["error_code"] == "CONSENT_REVOKED"
    denied = summary(api, key, third, pid)
    assert (
        denied.status_code == 409 and denied.json()["code"] == "CONFIRMATION_REQUIRED"
    )
    assert len(sent) == 2
    success(summary(api, key, third, pid, **approve))
    assert tick()
    due()
    assert tick()
    queue.pop(0)()
    assert len(sent) == 3


@pytest.mark.parametrize("logout_at", [1, 3])
def test_fulltext_logout_stops_before_next_chunk_or_merge(
    api, paper, monkeypatch, logout_at
):
    from app.modules.reading import prompts

    auth, create, sent = paper
    path = create("logout")
    parse_ready(api, auth, path, sent)
    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 12)
    requested = []

    def answer(prompt):
        requested.append(prompt)
        if len(requested) == logout_at:
            success(api.post("auth/logout", headers=auth))
        return '{"answer":"依据 [1]","sufficient":true}'

    key, pid, _ = setup_model(api, auth, monkeypatch, answer)
    response = api.post(
        path.replace("/parse", "/ask"),
        headers=key,
        json={
            "profile_id": pid,
            "revision": 1,
            "mode": "fulltext",
            "question": "结论？",
        },
    )
    assert response.status_code == 409 and response.json()["code"] == "SESSION_EXPIRED"
    assert len(requested) == logout_at


def test_repeated_selection_prefers_start_page():
    from app.modules.reading.locate import locate

    rows = [SimpleNamespace(text="重复文字", page_no=p) for p in (1, 5)]
    rows.append(SimpleNamespace(text="跨页内容", page_no=6))
    assert locate("重复文字", rows, 5)[0][0].page_no == 5
    assert locate("重复文字", rows)[0][0].page_no == 1
    assert [r.page_no for r, *_ in locate("文字 跨页", rows, 5)] == [5, 6]


def test_oversized_paragraph_budget_and_offsets(monkeypatch):
    from app.modules.reading import prompts

    text = "a" * 90000 + "中文！" * 300
    rows = [
        SimpleNamespace(ordinal=1, text=text),
        SimpleNamespace(ordinal=2, text="尾段"),
    ]
    chunks = prompts.summary_chunks(rows)
    assert len(chunks) == 2
    for chunk in chunks:
        assert prompts.estimate(prompts.numbered(chunk)) <= prompts.SUMMARY_CHUNK_TOKENS
    parts = [piece for chunk in chunks for piece in chunk]
    assert [piece.ordinal for piece in parts] == [1, 3, 2]
    assert parts[0].text + parts[1].text == text
    assert parts[1].start == len(parts[0].text)
    monkeypatch.setattr(prompts, "SUMMARY_MAX_CHUNKS", 1)
    with pytest.raises(ValueError, match="TOO_LONG"):
        prompts.summary_chunks(rows[:1])


def test_split_evidence_in_summary_and_fulltext(api, paper, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Paragraph, Run
    from app.modules.reading import prompts

    auth, create, sent = paper
    path = create("split")
    parse_ready(api, auth, path, sent)
    text = "a" * 160 + "结论在此"
    with Sessions.begin() as db:
        run = db.query(Run).filter_by(version_id=path.split("/")[1]).one()
        db.get(Paragraph, (run.id, 1)).text = text
    monkeypatch.setattr(prompts, "SUMMARY_CHUNK_TOKENS", 50)

    def answer(prompt):
        if "[4]" in prompt:
            return '{"answer":"结论 [4]","used":[4]}'
        return '{"answer":"未说明","sufficient":false}'

    key, pid, _ = setup_model(api, auth, monkeypatch, answer)
    queue = queue_pool(monkeypatch)
    op = success(summary(api, key, path.replace("/parse", "/summary"), pid))
    queue.pop(0)()
    view = success(api.get("operations/" + op["operation_id"], headers=auth))
    result = success(
        api.post(
            path.replace("/parse", "/ask"),
            headers=key,
            json={
                "profile_id": pid,
                "revision": 1,
                "mode": "fulltext",
                "question": "结论？",
            },
        )
    )
    for response in (view["result"], result):
        [item] = response["evidence"]
        assert item["ref"] == 4 and item["paragraph_ordinal"] == 1
        assert item["page_no"] == 1 and item["bbox"] == [1, 2, 30, 50]
        assert 0 < item["start_char"] < item["end_char"] == len(text)
        assert item["quote"] == text[item["start_char"] :]
