"""文献地图、主题检索和长选文回归。"""

import json
from uuid import uuid4

from app.modules.manuscript import chapter_flow, literature
from app.modules.reading.prompts import estimate
from test_reading import setup_model
from test_stage_one import signup, success


def library():
    names = [
        "联邦学习",
        "图像分割",
        "医学影像",
        "network compression",
        "client selection",
    ]
    return [
        {
            "title": names[i % 5] + str(i),
            "year": 2001 + i % 20,
            "abstract": ("实验 ablation " + names[i % 5] + " ") * 90,
        }
        for i in range(200)
    ]


def test_topics_and_expansion():
    papers = library()
    papers[-1] = {"title": "unusualtitle", "abstract": ""}
    papers[1]["title"] = "联邦学习 图像分割"
    tree = literature.build(papers)
    assert tree["count"] == 200 and tree["missing"] == 1
    assert set(range(1, 201)) == {i for t in tree["topics"] for i in t["papers"]}
    assert sum(2 in t["papers"] for t in tree["topics"]) >= 2
    assert tree["years"] == [2001, 2020]
    topic = next(t for t in tree["topics"] if "联邦学习" in t["label"])
    assert topic["methods"]["消融"] >= 39
    assert literature.expand_topic(tree, "T999") == []
    compact = literature.navigate({"papers": papers}, "unusualtitle")
    assert 200 in [p["paper"] for p in compact["papers"]]
    assert estimate(json.dumps(compact["literature_map"], ensure_ascii=False)) <= 3000
    calls = []

    def search(query, *, only=None):
        calls.append(only)
        return []

    ctx = {
        "chapters": [{"title": "方法", "focus": "概览"}],
        "papers": papers,
        "direction": {"text": "主题"},
    }
    plan = {
        "terms": [],
        "thesis": "方向",
        "goals": [{"query": "federated", "expand_topic": [topic["id"], "T999"]}],
    }
    chapter_flow.run(
        ctx,
        0,
        [],
        plan,
        None,
        search,
        lambda *_: {"query": ""},
        lambda data: {"text": "单元"},
    )
    assert calls == [None, set(topic["papers"])]


def test_large_scope(api, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.paper.model import Paper
    from app.modules.project.model import Project, ProjectPaper

    auth = signup(api, "m" + uuid4().hex[:10])
    other = signup(api, "n" + uuid4().hex[:10])
    key, _, calls = setup_model(api, auth, monkeypatch, '{"reply":"ok"}')
    pid = success(api.post("projects", headers=auth, json={"title": "地图"}))["id"]
    root = "projects/" + pid
    ids = []
    with Sessions.begin() as db:
        owner = db.get(Project, pid).owner_id
        for item in library():
            ident = str(uuid4())
            db.add(Paper(id=ident, owner_id=owner, **item))
            ids.append(ident)
        db.flush()
        db.add_all(
            ProjectPaper(owner_id=owner, project_id=pid, paper_id=k) for k in ids
        )
    endpoint = root + "/literature-map"
    tree = success(api.post(endpoint, headers=auth, json={"papers": ids}))
    assert tree["count"] == 200 and len(calls) == 1
    assert api.post(endpoint, headers=other, json={"papers": ids}).status_code == 404
    assert (
        api.post(endpoint, headers=auth, json={"papers": [str(uuid4())]}).status_code
        == 422
    )
    draft = success(
        api.post(
            root + "/manuscripts",
            headers=auth,
            json={
                "title": "写作",
                "custom_direction": "实验分析",
                "papers": ids,
                "kind": "review",
                "language": "zh",
            },
        )
    )
    base = "manuscripts/" + draft["id"]
    headers = {**key, "If-Match": "1"}
    chat = success(
        api.post(
            base + "/discussions/preview", headers=headers, json={"message": "研究空白"}
        )
    )
    assert chat["papers"] == 200 and chat["input_tokens"] < 44000
    assert chat["literature_map"]["count"] == 200
    req = base + "/discussions/preview"
    assert (
        api.post(
            req, headers=headers, json={"message": "地图T99有哪些空白"}
        ).status_code
        == 422
    )
    targeted = success(
        api.post(req, headers=headers, json={"message": "地图T1有哪些空白"})
    )
    assert targeted["route"] == "direction" and targeted["sources"] == chat["sources"]
    outline = success(api.post(base + "/outline/preview", headers=headers))
    assert outline["input_tokens"] < 44000
    with Sessions.begin() as db:
        db.get(Paper, ids[90]).abstract = "修改未展示的论文"
    assert (
        api.post(
            base + "/outline",
            headers=headers,
            json={"preview_id": outline["preview_id"], "confirmed": True},
        ).status_code
        == 409
    )
    chapters = [{"title": "绪论", "focus": "背景"}, {"title": "结论", "focus": "局限"}]
    success(api.put(base + "/outline", headers=headers, json={"chapters": chapters}))
    success(api.post(base + "/outline/confirm", headers={**key, "If-Match": "2"}))
    preview = success(
        api.post(base + "/writing/preview", headers={**key, "If-Match": "3"}, json={})
    )
    assert preview["units"] == 3 and len(calls) == 1
