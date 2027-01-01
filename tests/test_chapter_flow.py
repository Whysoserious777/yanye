"""可控的章节检索与跨章记忆测试。"""

import pytest
from app.modules.manuscript import chapter_flow as flow


@pytest.mark.parametrize(
    ("reply", "stop", "added"),
    [
        ({"query": "method"}, "duplicate", 0),
        ({"query": ""}, "sufficient", 0),
        ({"query": "new"}, "limit", 2),
        ({"query": "again"}, "no_new", 0),
        ({}, "invalid", 0),
    ],
)
def test_evidence(reply, stop, added):
    context = {
        "title": "论文",
        "language": "zh",
        "kind": "review",
        "requirements": "",
        "direction": {"text": "主题"},
        "papers": [{"title": "A"}],
        "chapters": [{"title": "Method", "focus": "定义"}],
    }
    saved = []

    def call(prompt, limit):
        if limit == flow.PLAN:
            return {"thesis": "不完整计划", "terms": [], "goals": []}
        assert "算法定义" in prompt
        return reply

    def search(query):
        return [
            {"paper": 1, "version_id": "private", "text": str(i)}
            for i in range(9 if query == "new" else 0, 14 if query == "new" else 12)
        ]

    prompts = []

    def write(data):
        prompts.append(data)
        return {"text": "正文"}

    result = flow.run(context, 0, [], None, saved.append, search, call, write)
    assert saved[0]["source"] == "outline"
    assert result["added"] == added and result["stop"] == stop
    assert len(result["hits"]) == 8
    assert result["pool_size"] == 12 + added
    if added:
        assert {"12", "13"} <= {h["text"] for h in result["hits"]}
    assert "version_id" not in prompts[0]["evidence"][0]
    assert len(result["queries"]) == (2 if stop in ("limit", "no_new") else 1)


def test_edit_and_memory():
    x = "A" * 3000
    new = x + "新数据" + x
    edited = {
        "title": "已修改",
        "text": new,
        "edited": True,
        "summary": "过期摘要",
        "edit_excerpt": flow.edit_excerpt(x + x, new),
    }
    rows = flow.memory(
        [edited]
        + [
            {
                "title": "前文",
                "text": x + "结论",
                "edited": False,
                "summary": "有效摘要",
            }
        ]
        * 18
    )
    assert "新数据" in rows[0]["recent_edit"] and "summary" not in rows[0]
    assert all("结论" in r["text"] and r["summary"] == "有效摘要" for r in rows[1:])
    assert len(flow.packed(rows)) < 15000
    assert flow.focus_rule("实验结果") != flow.focus_rule("引言")


def test_budget():
    payload = {
        "papers": [{"title": "A", "abstract": "长" * 1500}] * 28,
        "plan": {"terms": [], "thesis": "主题", "goals": []},
        "chapters": [{"title": "本章", "focus": "目标"}],
        "previous": [],
        "goal": "目标",
        "evidence": [{"paper": 1, "text": "原文"}],
        "materials": ["个人数据"],
    }
    data = flow.fit(payload)
    assert len(data["papers"]) == 28 and "abstract" not in data["papers"][0]
    assert (
        data["goal"] == "目标"
        and data["materials"] == payload["materials"]
        and data["evidence"] == payload["evidence"]
    )
    assert "abstract" in payload["papers"][0]


@pytest.mark.parametrize(
    ("title", "papers", "limit"),
    [
        ("绪论", 8, 30),
        ("研究现状", 21, 40),
        ("方法综述", 100, 50),
        ("Introduction", 60, 50),
        ("Related Work", 50, 50),
        ("实验结果", 7, 10),
        ("Methods", 80, 20),
    ],
)
def test_chapter_limits(title, papers, limit):
    assert flow.chapter_limit(title, papers) == limit


@pytest.mark.parametrize("word", ["研究", "test "])
def test_large_chapter(word):
    context = {
        "papers": [{"title": str(i), "abstract": "长" * 1500} for i in range(100)],
        "chapters": [{"title": "Introduction", "focus": "现状"}],
        "direction": {"text": "选题"},
    }
    plan = {"terms": [], "thesis": "主题", "goals": [{"query": "research"}]}

    def search(q):
        return [
            {
                "paper": i,
                "parent_id": str(i),
                "page": i,
                "text": word * (2000 // len(word)) + str(i),
                "_match": word * (480 // len(word)),
                "version_id": "private",
            }
            for i in range(1, 61)
        ]

    def assess(prompt, limit):
        assert flow.estimate(prompt) < 44000
        return {"query": ""}

    prompts = []

    def write(data):
        prompts.append(data)
        return {"text": "正文"}

    actual = flow.run(context, 0, [], plan, None, search, assess, write)
    assert actual["pool_size"] == 50 and len(prompts) == 2
    assert len(actual["hits"]) == 24
    assert all(
        len(p["evidence"]) == 12 and "abstract" not in p["papers"][0] for p in prompts
    )
    data, hits = flow.allocate(dict(context, plan=plan, previous=[]), search("")[:50])
    result = {"hits": hits}
    assert len(data["evidence"]) == len(result["hits"]) == 50
    assert len({h["paper"] for h in data["evidence"]}) == 50
    assert flow.estimate(flow.packed(data)) <= 42000
    assert all("_match" not in h for h in result["hits"])
    assert data["evidence"] == flow.compact(result["hits"])
    if word == "研究":
        assert any(h.get("excerpt") for h in result["hits"])
        assert not result["hits"][0].get("excerpt")


def test_caption_adjacency():
    caption = {"paper": 1, "ranges": [[8, 323, 2224, 8]]}
    table = {"paper": 1, "ranges": [[7, 2332, 3959, 7], [8, 0, 323, 8]]}
    assert flow.adjacency([caption, table, dict(table, paper=2), {}]) == [[2, 1]]
    assert not flow.adjacency([caption, dict(table, ranges=[[8, 0, 320, 8]])])
