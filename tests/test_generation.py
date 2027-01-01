"""正文任务使用隔离测试账号，按需推进工作线程。"""

from uuid import uuid4

import pytest
from test_reading import setup_model
from test_stage_one import signup, success


@pytest.mark.parametrize(
    "mode",
    [
        "chapter",
        "auto",
        "cancel",
        "pause",
        "expire",
        "units",
        "length",
        "overflow",
        "review",
    ],
)
def test_generation(api, monkeypatch, mode):
    from app.infrastructure.http import ExternalError
    from app.modules.manuscript import generation as gen

    auth = signup(api, "w" + uuid4().hex[:10])
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "正文"}))["id"]
    )
    draft = {
        "title": "正文",
        "language": "zh",
        "kind": "empirical",
        "custom_direction": "方向甲",
        "research_plans": {
            "empirical": {"validation": "test_control"},
            "review": {"validation": "other_mode"},
        },
    }
    if mode == "chapter":
        selected = success(
            api.post(
                project + "/materials",
                headers=auth,
                data={
                    "name": "采样",
                    "role": "idea",
                    "text": "无关" * 2000 + "实验假设ABC",
                },
            )
        )
        draft["materials"] = [selected["id"]]
        success(
            api.patch(
                "materials/" + selected["id"],
                headers=auth,
                json={"revision": 1, "role": "experiment", "text": "实验新版XYZ"},
            )
        )
        success(
            api.post(
                project + "/materials",
                headers=auth,
                data={"name": "实验", "text": "实验未选QQQ"},
            )
        )
    path = (
        "manuscripts/"
        + success(api.post(project + "/manuscripts", headers=auth, json=draft))["id"]
    )
    url = path + "/writing"

    def respond(prompt):
        if "独立论文审稿人" in prompt:
            return '{"issues":[]}'
        if "制定全文写作计划" in prompt:
            return (
                '{"thesis":"核心问题","terms":["术语甲"],"goals":['
                + ",".join(['{"objective":"目标","query":"term"}'] * 4)
                + "]}"
            )
        if mode in ("length", "overflow"):
            import json

            return json.dumps(
                {"text": "文" * (201 if mode == "overflow" or len(calls) == 3 else 100)}
            )
        if mode == "units" and len(calls) == 4:
            raise ExternalError("TIMEOUT", "超时")
        if mode == "auto" and len(calls) == 6:
            raise ExternalError("TIMEOUT", "超时")
        if mode == "cancel":
            success(
                api.post(
                    "jobs/" + job["id"] + "/cancel", headers=auth, json={"attempt": 1}
                )
            )
        return '{"text":"原始正文","summary":"旧结论"}'

    key, _, calls = setup_model(api, auth, monkeypatch, respond)

    def headers(n):
        return {**key, "If-Match": str(n)}

    def status():
        return success(api.get(url, headers=auth))

    queue = []
    from concurrent.futures import Future
    from unittest.mock import MagicMock

    timers = []

    def submit(fn, *args):
        queue.append((fn, args))
        return Future()

    def timer(_, callback):
        timers.append(callback)
        return MagicMock()

    monkeypatch.setattr(gen, "Timer", timer)
    monkeypatch.setattr(gen.pool, "submit", submit)

    def advance():
        fn, args = queue.pop(0)
        fn(*args)

    chapters = [{"title": "章" + str(i), "focus": "实验"} for i in range(4)]
    if mode == "units":
        chapters[0] = {"title": "研究现状", "focus": "技术脉络、对比、展望，1800字"}
    success(api.put(path + "/outline", headers=headers(1), json={"chapters": chapters}))
    assert api.post(url + "/preview", headers=headers(2), json={}).status_code == 409
    success(api.post(path + "/outline/confirm", headers=headers(2)))
    options = {"mode": "chapter" if mode == "chapter" else "auto"}
    if mode in ("length", "overflow"):
        options.update(total_target=400, chapter_targets=[100, None, None, None])
    if mode == "review":
        options["review_units"] = True
    p = success(api.post(url + "/preview", headers=headers(3), json=options))
    payload = dict(options, preview_id=p["preview_id"], confirmed=True)
    if mode == "review":
        assert p["calls"] == 25 and p["review_calls"] == 20
        assert (
            api.post(
                url, headers=headers(3), json=dict(payload, review_units=False)
            ).status_code
            == 409
        )
        success(api.post(url, headers=headers(3), json=payload))
        advance()
        result = status()
        assert result["job"]["state"] == "succeeded" and len(calls) == 10
        assert all(
            b["retrieval"]["audit"][0]["review"]["status"] == "passed"
            for b in result["blocks"]
        )
        return
    if mode in ("length", "overflow"):
        assert p["targets"] == [100] * 4 and p["calls"] == 13
        assert (
            api.post(
                url, headers=headers(3), json=dict(payload, total_target=500)
            ).status_code
            == 409
        )
        success(api.post(url, headers=headers(3), json=payload))
        advance()
        actual = status()
        if mode == "overflow":
            assert (
                actual["job"]["error_code"] == "LENGTH_MISMATCH"
                and not actual["blocks"]
            )
            assert len(calls) == 5
        else:
            assert (
                actual["job"]["state"] == "succeeded"
                and actual["job"]["counts"] == [100] * 4
            )
            assert len(calls) == 7 and "revision" in calls[3]
        return
    job = success(api.post(url, headers=headers(3), json=payload))
    assert (
        job["total"] == 4
        and p["calls"] == (7 if mode == "units" else 5)
        and p["chapters"] == 4
    )
    assert job["state"] == "queued"
    assert api.patch(path, headers=headers(3), json=draft).status_code == 409
    assert api.post(url, headers=headers(3), json=payload).status_code == 409
    action = {"job_id": job["id"], "attempt": 1, "action": "continue"}
    if mode == "expire":
        from app.infrastructure.database.session import Sessions

        with Sessions.begin() as db:
            db.get(gen.Job, job["id"]).lease_until = gen.now() + gen.timedelta(
                seconds=5
            )
        timers.pop(0)()
        with Sessions.begin() as db:
            queued = db.get(gen.Job, job["id"])
            assert gen.utc_time(queued.lease_until) > gen.now() + gen.timedelta(
                minutes=6
            )
            assert queued.state == "queued"
            db.get(gen.Job, job["id"]).lease_until = gen.now() - gen.timedelta(
                minutes=1
            )
            db.flush()
            gen.repository.recover_writing(db)
        advance()
        assert status()["job"]["error_code"] == "QUEUE_INTERRUPTED"
        assert not status()["job"]["risk"] and len(calls) == 1
        return
    if mode == "pause":
        success(
            api.post(
                url + "/action", headers=headers(3), json=dict(action, action="pause")
            )
        )
    advance()
    s = status()
    if mode == "cancel":
        assert not s["blocks"] and s["job"]["state"] == "cancelled"
        return
    if mode == "units":
        assert not s["blocks"] and s["job"]["units_completed"] == 1
        assert p["units"] == 6
        success(
            api.post(
                url + "/action",
                headers=headers(3),
                json=dict(action, action="retry", confirm_risk=True),
            )
        )
        advance()
        finished = status()
        assert finished["job"]["state"] == "succeeded"
        assert len(calls) == 9 and calls[3] == calls[4] and "原始正文" in calls[4]
        assert finished["blocks"][0]["text"] == "原始正文\n\n原始正文\n\n原始正文"
        assert len(finished["blocks"][0]["retrieval"]["audit"]) == 3
        return
    if mode == "auto":
        assert len(s["blocks"]) == 3 and s["job"]["risk"]
        action["action"] = "retry"
        assert (
            api.post(url + "/action", headers=headers(6), json=action).status_code
            == 409
        )
        action["confirm_risk"] = True
        success(api.post(url + "/action", headers=headers(6), json=action))
        advance()
        assert status()["job"]["state"] == "succeeded" and len(calls) == 7
        return
    if mode == "chapter":
        refs = s["blocks"][0]["retrieval"]["audit"][0]["materials"]
        assert refs[0]["source"] == "M1" and all('"M1"' not in c for c in calls)
        assert refs[0]["name"] == "采样" and all("采样" not in c for c in calls)
        assert refs[0]["role"] == "idea" and refs[0]["revision"] == 1
        assert "实验假设ABC" in refs[0]["text"] and "实验假设ABC" in calls[2]
        assert not any("实验新版XYZ" in c or "实验未选QQQ" in c for c in calls)
    assert s["job"]["state"] == "waiting" and len(s["blocks"]) == 1
    assert all("test_control" in c and "other_mode" not in c for c in calls[1:])
    assert (
        api.patch(path, headers=headers(4), json=dict(draft, kind="review")).status_code
        == 409
    )
    success(
        api.put(
            url + "/chapters/1", headers=headers(4), json={"text": "只使用两个数据集"}
        )
    )
    assert not queue and len(calls) == 3
    partial_version = success(
        api.post(path + "/revisions", headers=headers(5), json={"name": "首章定稿"})
    )
    assert api.post(url + "/action", headers=headers(4), json=action).status_code == 409
    success(api.post(url + "/action", headers=headers(5), json=action))
    advance()
    assert "只使用两个数据集" in calls[-1] and "旧结论" not in calls[3]
    assert "术语甲" in calls[-1] and status()["job"]["plan"]["source"] == "model"
    if mode == "chapter":
        for i in range(2, 5):
            success(
                api.post(
                    url + "/action",
                    headers=headers(4 + i),
                    json=dict(action, attempt=i),
                )
            )
            if i < 4:
                advance()
    assert status()["job"]["state"] == "succeeded" and len(calls) == 6
    completed = status()

    def restore(record_id, version):
        return success(
            api.post(
                "revisions/" + record_id + "/restore",
                headers=headers(version),
                json={"confirmed": True},
            )
        )["version"]

    restored = restore(partial_version["id"], completed["version"])
    assert status()["job"]["state"] == "waiting"
    assert status()["job"]["completed"] == 1
    assert status()["blocks"][0]["text"] == "只使用两个数据集"
    backup = next(
        r
        for r in success(api.get(path + "/revisions", headers=auth))
        if r["kind"] == "backup"
    )
    restore(backup["id"], restored)
    assert status()["blocks"] == completed["blocks"]
    assert status()["job"]["state"] == "succeeded" and len(calls) == 6
