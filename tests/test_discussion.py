"""验证路由、权限、预览绑定和显式采用。"""

import json
from uuid import uuid4

from test_reading import setup_model
from test_stage_one import signup, success


def test_routes(api, monkeypatch):
    auth = signup(api, "chat" + uuid4().hex[:8])
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "选题"}))["id"]
    )
    mid = success(
        api.post(
            project + "/materials",
            headers=auth,
            data={"name": "notes", "text": "secret_notes"},
        )
    )["id"]
    draft = {
        "title": "my_topic",
        "research_plans": {
            "empirical": {"gap": "active_gap"},
            "review": {"gap": "inactive_gap"},
        },
        "custom_direction": "my_direction",
        "requirements": "no_gpu",
        "language": "zh",
        "kind": "empirical",
        "materials": [mid],
    }
    path = (
        "manuscripts/"
        + success(api.post(project + "/manuscripts", headers=auth, json=draft))["id"]
    )
    base = path + "/discussions"
    answer = {"reply": "好"}
    key, _, calls = setup_model(api, auth, monkeypatch, lambda p: json.dumps(answer))
    headers = {**key, "If-Match": "1"}
    other = signup(api, "oth" + uuid4().hex[:8])
    assert api.get(base, headers=other).status_code == 404

    def send(message, route, **kw):
        data = dict(message=message, **kw)
        p = success(api.post(base + "/preview", headers=headers, json=data))
        assert p["route"] == route
        payload = dict(data, preview_id=p["preview_id"], confirmed=True)
        result = success(api.post(base, headers=headers, json=payload))
        assert api.post(base, headers=headers, json=payload).status_code == 409
        return result

    send("你好", "casual")
    assert "my_topic" not in calls[-1] and "no_gpu" not in calls[-1]
    assert "active_gap" not in calls[-1]
    answer["direction"] = "另一方向"
    answer["plan"] = {"contribution": "可检验的假设"}
    row = send("选题", "direction")
    assert (
        "my_direction" in calls[-1]
        and "secret_notes" not in calls[-1]
        and "no_gpu" in calls[-1]
    )
    assert row["turns"][-1]["answer"]["plan"]["contribution"] == "可检验的假设"
    assert row["turns"][-1]["kind"] == "empirical"
    assert "active_gap" in calls[-1] and "inactive_gap" not in calls[-1]
    assert (
        success(api.get(path, headers=auth))["research_plans"]
        == draft["research_plans"]
    )
    tid = row["id"]
    send("换一个", "direction", thread=tid)
    assert "另一方向" in calls[-1]
    answer = {
        "reply": "大纲",
        "outline": {
            "chapters": [{"title": "A", "focus": "B"}, {"title": "C", "focus": "D"}]
        },
    }
    row = send("讨论大纲", "outline", thread=tid)
    assert (
        "secret_notes" in calls[-1]
        and "另一方向" in calls[-1]
        and "换一个" in calls[-1]
    )
    assert success(api.get(path, headers=auth))["outline"] is None
    valid = answer
    answer = {"reply": "完整回复", "outline": {"chapters": []}}
    fallback = send("大纲", "outline")["turns"][-1]["answer"]
    assert "完整回复" in fallback["reply"] and "outline" not in fallback
    answer = valid
    assert api.get(base + "/" + tid, headers=other).status_code == 404
    assert (
        api.delete(base + "/" + tid + "?revision=1", headers=other).status_code == 404
    )
    assert api.delete(base + "/" + tid + "?revision=1", headers=auth).status_code == 409
    success(
        api.patch(
            base + "/" + tid,
            headers=auth,
            json={"revision": row["revision"], "title": "历史"},
        )
    )
    assert (
        api.post(
            base + "/preview", headers=headers, json={"message": "正文"}
        ).status_code
        == 409
    )
    success(api.put(path + "/outline", headers=headers, json=answer["outline"]))
    headers["If-Match"] = "2"
    success(api.post(path + "/outline/confirm", headers=headers))
    headers["If-Match"] = "3"
    answer = {"reply": "段落"}
    send("写第三章", "body", chapter=1)
    assert '"chapter":' in calls[-1]
    answer = {"route": "direction"}
    assert send("该怎么做", "clarify")["suggested"] == "direction"
    changed = success(
        api.patch(path, headers=headers, json=dict(draft, custom_direction="new"))
    )
    assert changed["outline"]["stale"] and not changed["outline"]["confirmed"]


def test_review_requires_paper_for_outline(api, monkeypatch):
    auth = signup(api, "review" + uuid4().hex[:8])
    project = success(api.post("projects", headers=auth, json={"title": "综述"}))
    draft = success(
        api.post(
            "projects/" + project["id"] + "/manuscripts",
            headers=auth,
            json={"title": "综述", "kind": "review", "language": "zh"},
        )
    )
    key, _, calls = setup_model(api, auth, monkeypatch, lambda _: "{}")
    initial_calls = len(calls)
    headers = {**key, "If-Match": "1"}
    url = "manuscripts/" + draft["id"] + "/discussions/preview"
    for mode in ("auto", "outline"):
        data = {"mode": mode, "message": "请生成大纲"}
        response = api.post(url, headers=headers, json=data)
        assert response.status_code == 422 and "NO_PAPER" in response.text
    data = {"mode": "direction", "message": "讨论方向"}
    assert success(api.post(url, headers=headers, json=data))["route"] == "direction"
    assert len(calls) == initial_calls


def test_writing_format():
    from app.modules.llm.service import decode_writing

    def parse(text):
        return decode_writing(text, "writing_chat")

    assert parse('{"reply":"a\nb"} 附注') == {"reply": "a\nb"}
    result = parse('{"reply":"已整理","outline":{"chapters":[')
    assert "已整理" in result["reply"] and "outline" not in result
    assert "示例" in parse('{"reply":"示例","outline":invalid}')["reply"]
