"""使用隔离账号和模拟模型验证大纲流程。"""

import json
from uuid import uuid4

import pytest
from test_reading import setup_model
from test_stage_one import signup, success


@pytest.mark.parametrize("language", ["zh", "en"])
@pytest.mark.parametrize("kind", ["empirical", "review"])
def test_outline(api, paper, monkeypatch, kind, language):
    auth, create, _ = paper
    chapters = [
        {"title": t, "focus": t}
        for t in (
            ["背景", "结论"] if language == "zh" else ["Background", "Conclusion"]
        )
    ]
    key, _, calls = setup_model(
        api, auth, monkeypatch, json.dumps({"chapters": chapters})
    )
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "写作"}))["id"]
    )
    create("selected")
    pid = success(api.get("papers", headers=auth))["items"][0]["id"]
    success(api.put(project + "/papers/" + pid, headers=auth))

    def material(text):
        return success(
            api.post(
                project + "/materials",
                headers=auth,
                data={"name": "hidden_filename", "text": text},
            )
        )["id"]

    material("unselected_secret")
    body = {
        "title": "Topic",
        "research_plans": {
            "empirical": {"contribution": "proposed_change"},
            "review": {"contribution": "review_comparison"},
        },
        "language": language,
        "kind": kind,
        "materials": [material("selected_text")],
        "papers": [pid],
    }
    draft = success(api.post(project + "/manuscripts", headers=auth, json=body))
    path = "manuscripts/" + draft["id"]
    base = path + "/outline"

    def headers(v):
        return {**key, "If-Match": str(v)}

    other = signup(api, "o" + uuid4().hex[:10])
    assert (
        api.post(base + "/preview", headers={**other, "If-Match": "1"}).status_code
        == 404
    )
    assert api.post(base + "/confirm", headers=headers(1)).status_code == 409
    preview = success(api.post(base + "/preview", headers=headers(1)))
    data = {"preview_id": preview["preview_id"], "confirmed": True}
    result = success(api.post(base, headers=headers(1), json=data))
    assert not result["blocks"] and not result["outline"]["confirmed"]
    assert result["outline"]["chapters"] == chapters
    assert (
        "selected_text" in calls[-1]
        and "unselected_secret" not in calls[-1]
        and "hidden_filename" not in calls[-1]
    )
    assert ("proposed_change" in calls[-1]) == (kind == "empirical")
    assert ("review_comparison" in calls[-1]) == (kind == "review")
    assert ("英文" if language == "en" else "中文") in calls[-1]
    assert ("文献综述" if kind == "review" else "实证研究") in calls[-1]
    assert api.post(base, headers=headers(2), json=data).status_code == 409
    chapters.reverse()
    success(api.put(base, headers=headers(2), json={"chapters": chapters}))
    assert api.post(base + "/confirm", headers=headers(2)).status_code == 409
    saved = success(api.post(base + "/confirm", headers=headers(3)))
    assert saved["outline"]["confirmed"] and saved["outline"]["chapters"] == chapters
    assert saved["blocks"] == [] and len(calls) == 2
    changed = success(
        api.patch(path, headers=headers(4), json=dict(body, title="changed"))
    )
    assert changed["outline"]["stale"] and not changed["outline"]["confirmed"]
    assert api.post(base + "/confirm", headers=headers(5)).status_code == 409


def test_invalid_and_late(api, monkeypatch):
    auth = signup(api, "d" + uuid4().hex[:10])
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "写作"}))["id"]
    )
    body = {"title": "a", "language": "zh", "kind": "empirical"}
    path = (
        "manuscripts/"
        + success(api.post(project + "/manuscripts", headers=auth, json=body))["id"]
    )
    base = path + "/outline"

    def answer(prompt):
        if len(calls) == 2:
            return '{"chapters":[]}'
        success(api.patch(path, headers=headers, json=dict(body, title="新版")))
        return '{"chapters":[{"title":"A","focus":"A"},{"title":"B","focus":"B"}]}'

    key, _, calls = setup_model(api, auth, monkeypatch, answer)
    headers = {**key, "If-Match": "1"}
    for status in (502, 409):
        preview = success(api.post(base + "/preview", headers=headers))
        data = {"preview_id": preview["preview_id"], "confirmed": True}
        assert api.post(base, headers=headers, json=data).status_code == status
        assert api.post(base, headers=headers, json=data).status_code == 409
    result = success(api.get(path, headers=auth))
    assert result["title"] == "新版" and result["outline"] is None and len(calls) == 3


def test_switch_plan(api):
    auth = signup(api, "rp" + uuid4().hex[:10])
    project = success(api.post("projects", headers=auth, json={"title": "写作模式"}))[
        "id"
    ]
    url = f"projects/{project}/manuscripts"
    fields = {"title": "题目", "language": "zh"}
    assert api.post(url, headers=auth, json=fields).status_code == 422
    fields["kind"] = "empirical"
    assert (
        api.post(
            url,
            headers=auth,
            json=dict(fields, research_plans={"review": {"gap": "字" * 601}}),
        ).status_code
        == 422
    )
    plans = {
        "empirical": {"contribution": "实验设计"},
        "review": {"baseline": "文献分类"},
    }
    row = success(api.post(url, headers=auth, json=dict(fields, research_plans=plans)))
    path = "manuscripts/" + row["id"]

    def headers(n):
        return {**auth, "If-Match": str(n)}

    outline = {
        "chapters": [
            {"title": "绪论", "focus": "问题"},
            {"title": "实验", "focus": "验证"},
        ]
    }
    success(api.put(path + "/outline", headers=headers(1), json=outline))
    success(api.post(path + "/outline/confirm", headers=headers(2)))
    changed = success(
        api.patch(path, headers=headers(3), json=dict(fields, kind="review"))
    )
    assert changed["research_plans"] == plans
    assert changed["outline"]["stale"] and not changed["outline"]["confirmed"]
    assert changed["outline"]["chapters"] == outline["chapters"]
    assert api.post(path + "/outline/confirm", headers=headers(4)).status_code == 409
    success(api.patch(path, headers=headers(4), json=fields))
    success(api.put(path + "/outline", headers=headers(5), json=outline))
    success(api.post(path + "/outline/confirm", headers=headers(6)))
    plans["empirical"]["gap"] = "新问题"
    changed = success(
        api.patch(path, headers=headers(7), json=dict(fields, research_plans=plans))
    )
    assert changed["outline"]["stale"] and not changed["outline"]["confirmed"]
