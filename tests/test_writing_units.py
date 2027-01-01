"""单元级篇幅、主题和引用覆盖测试。"""

import pytest
from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import writing_units as units


@pytest.mark.parametrize(
    ("language", "requirements", "focus", "count", "size"),
    [
        ("zh", "研究现状3000字，方法800字", "背景", 5, 3000),
        ("zh", "每章350字", "背景", 1, 350),
        ("zh", "全文6000字", "背景", 5, 3000),
        ("zh", "全文6000字，方法1800字", "背景", 7, 4200),
        ("zh", "", "背景，约3002字", 5, 3002),
        ("en", "1,750 words per chapter", "Background", 5, 1750),
        ("en", "700 words in total", "Background", 1, 350),
    ],
)
def test_size(language, requirements, focus, count, size):
    context = {
        "language": language,
        "requirements": requirements,
        "papers": [],
        "chapters": [
            {"title": "研究现状", "focus": focus},
            {"title": "方法", "focus": "模型"},
        ],
    }
    s = units.schedule(context, 0)
    assert (s["count"], s["size"]) == (count, size)
    names = ["主题"] * count
    done = []
    total = 0
    for _ in names:
        u = units.unit_context(s, names, done, language)
        total += u["target"]
        done.append(units.record({"text": "前文"}, [], u["topic"]))
    assert total == size


def test_coverage_and_extra():
    topics = ["alpha", "beta", "gamma", "delta", "epsilon"]
    ctx = {
        "language": "zh",
        "papers": [{"title": str(i)} for i in range(100)],
        "chapters": [{"title": "研究现状", "focus": "3000字"}],
        "direction": {"text": "主题"},
    }
    plan = {
        "terms": [],
        "thesis": "方向",
        "goals": [{"query": "alpha", "topics": topics}],
    }
    queries = []

    def search(q):
        queries.append(q)
        if q == "gamma":
            return [{"paper": 99, "parent_id": "extra", "text": "gamma evidence"}]
        return [
            {
                "paper": i + 1,
                "parent_id": str(i),
                "text": ("alpha", "beta", "delta", "epsilon")[i % 4],
            }
            for i in range(50)
        ]

    prompts = []

    def write(data):
        prompts.append(data)
        assert len(data["evidence"]) == 15
        paper = data["evidence"][0]["paper"]
        return {"text": f"引用[{paper}]", "summary": "摘要"}

    state = flow.run(ctx, 0, [], plan, None, search, lambda *_: {"query": ""}, write)
    assert len(queries) == 2 and queries[1] == "gamma"
    assert state["added"] == 1 and state["pool_size"] == 50
    assert len(prompts) == 5 and len(state["hits"]) >= 45
    assert prompts[2]["evidence"][0]["text"] == "gamma evidence"
    assert "引用" in prompts[1]["unit"]["previous_end"]
    for data, audit in zip(prompts, state["audit"], strict=True):
        assert data["unit"]["target"] == 600
        assert audit["cited"] == [data["evidence"][0]["paper"]]
        assert data["evidence"] == flow.compact(
            [state["hits"][n - 1] for n in audit["refs"]]
        )
