"""写作指南与前文衔接。"""

import pytest
from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import chapter_strategy, prose
from pydantic import ValidationError


def test_model_language():
    from app.modules.manuscript import generation

    reply = {"text": "正文", "language": "zh"}
    assert generation.model_body(reply, "zh") == {"text": "正文", "summary": ""}
    with pytest.raises(ValidationError):
        generation.model_body(reply, "en")
    with pytest.raises(ValidationError):
        generation.model_body({**reply, "unknown": 1}, "zh")


def test_guide():
    for role in chapter_strategy.GUIDANCE:
        assert "已写要点" in chapter_strategy.guide(role, "review")
    assert "全交叉" in chapter_strategy.guide("experiment", "empirical")
    assert "全交叉" not in chapter_strategy.guide("experiment", "review")
    assert "全交叉" not in chapter_strategy.guide("intro", "empirical")
    assert prose.issues("本单元先讨论这一问题。", {}, [])


def test_memory_with_evidence_and_edits():
    audit = [{"point": f"判断{i}及适用条件" + "文" * 80} for i in range(12)]
    block = {
        "title": "方法",
        "text": "首段" * 600 + "\n中段新定义\n" + "末段" * 600,
        "edited": False,
        "retrieval": {"audit": audit},
    }
    rows = flow.memory([block] * 19)
    assert all(len(r["covered"]) == 12 and "判断11" in r["covered"][-1] for r in rows)
    data = {
        "previous": rows,
        "current": {"focus": "方法"},
        "unit": {"topic": "定义"},
        "papers": [],
        "plan": {"terms": [], "thesis": "题目"},
        "chapters": [],
        "evidence": ["文" * 35000],
    }
    reduced = flow.fit(data)
    assert all("判断11" in r["covered"][-1] for r in reduced["previous"])
    block.update(edited=True, summary="旧摘要")
    data.update(previous=flow.memory([block]), evidence=["文" * 2000])
    assert "中段新定义" in data["previous"][0]["covered"]
    flow.expand_history(data, [block], [{"text": "本章第一段"}])
    assert data["previous"][0]["text"] == block["text"]
    assert "旧摘要" not in str(data) and "判断" not in str(data)
    assert data["unit"]["written"] == "本章第一段"
    data.update(previous=flow.memory([block]), evidence=["文" * 39300])
    flow.expand_history(data, [block], [])
    assert "中段新定义" in data["previous"][0]["related_passages"]
    assert flow.estimate(flow.packed(data)) <= 42000


def test_two_chapters():
    ctx = {
        "language": "zh",
        "kind": "empirical",
        "papers": [],
        "requirements": "",
        "direction": {"text": "研究"},
        "chapters": [
            {"title": "方法", "focus": "比较"},
            {"title": "实验设计", "focus": "对照"},
        ],
        "targets": [1200, 600],
    }
    plan = {
        "terms": [],
        "thesis": "研究",
        "goals": [{"objective": "研究", "query": "研究", "topics": ["问题", "分析"]}]
        * 2,
    }
    seen = []

    def write(data):
        seen.append(data)
        return {"text": "例" * 600, "summary": f"已论证{len(seen)}"}

    def run(i, blocks):
        return flow.run(ctx, i, blocks, plan, None, None, None, write)

    first = run(0, [])
    assert seen[1]["unit"]["written"] == "例" * 600
    run(
        1,
        [
            {
                "title": "方法",
                "edited": False,
                "text": first["result"]["text"],
                "retrieval": {"audit": first["audit"]},
            }
        ],
    )
    assert seen[-1]["previous"][0]["covered"] == ["已论证1", "已论证2"]
    assert "全交叉" in seen[-1]["guide"]
