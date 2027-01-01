"""批量请求的范围、预算与续写。"""

from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import knowledge_channel as channel


def test_request_limits():
    raw = [
        {"topic": "T0", "paper": 2, "query": "invalid"},
        {"paper": True, "query": "invalid"},
        {"kind": "unknown", "query": "invalid"},
        {"query": "invalid", "version_id": "a"},
        "expand_topic:T999 runtime",
        {"query": "Runtime  cost"},
        "runtime COST",
        {"query": "runtime cost", "paper": 2},
        "expand_topic:T1 runtime",
        "overflow",
    ]
    rows = channel.batch(raw, 2, ["runtime cost"])
    assert [r.label for r in rows] == ["[2] runtime cost", "expand_topic:T1 runtime"]
    assert rows[0].scope([{"title": "A"}]) == set()
    assert rows[1].scope([{"title": "A"}]) == {1}
    assert channel.batch(raw[:5], 2) is None
    assert channel.batch([], 2) == []
    assert channel.batch(["x", "X", "y", "z"], 2)[1].query == "y"


def test_conditions_request():
    raw = {
        "kind": "conditions",
        "query": "baseline and evaluation conditions",
        "topic": "T1",
    }
    req = channel.batch([raw], 1)[0]
    assert req.kind == "metric" and req.topic == "T1"
    assert channel.batch([dict(raw, paper=1)], 1) is None


def test_rank():
    req = channel.Request(query="test", kind="counter")
    rows = [
        (i, {"text": s}) for i, s in enumerate(["method", "however", "背景", "局限"])
    ]
    assert [i for i, _ in req.rank(rows)] == [1, 0, 3, 2]


def test_batch_resume():
    ctx = {
        "papers": [{"title": str(i)} for i in range(10)],
        "chapters": [{"title": "研究现状", "focus": "1800字"}],
        "direction": {"text": "主题"},
    }
    plan = {
        "terms": [],
        "thesis": "方向",
        "goals": [{"query": "overview", "topics": ["x", "y", "z"]}],
    }
    searches, calls, saves, writes = [], [], [], []

    def search(q, *, only=None):
        searches.append((q, only))
        if q == "cost":
            return [{"paper": 1, "text": "original", "parent_id": "a"}] + [
                {"paper": 2, "text": f"cost {i}"} for i in range(20)
            ]
        if q == "algorithm":
            return [{"paper": 3, "text": "algorithm"}]
        return [{"paper": 1, "text": "original", "parent_id": "a"}]

    def assess(prompt, limit):
        assert "literature_map" in prompt and "requests" in prompt
        calls.append(limit)
        return {
            "requests": [
                {"query": "cost", "kind": "metric"},
                {"query": "algorithm", "paper": 3, "kind": "method"},
                {"query": "invalid", "topic": "T99"},
                {"query": "over"},
            ]
        }

    def write(payload):
        assert all("_request" not in h for h in payload["evidence"])
        writes.append(payload)
        return {"text": "正文[3]"}

    result = flow.run(
        ctx, 0, [], plan, None, search, assess, write, checkpoint=saves.append
    )
    assert len(searches) == 3 and searches[-1] == ("algorithm", {3})
    assert len(writes) == 3 and calls == [flow.ASSESS]
    assert result["added"] == 8
    assert result["requests"][2]["unavailable"]
    assert len(result["requests"][1]["refs"]) == 1
    pos = result["requests"][1]["refs"][0]
    assert result["hits"][pos - 1]["text"] == "algorithm"
    resumed = flow.run(ctx, 0, [], plan, None, search, assess, write, resume=saves[0])
    assert resumed["requests"] == result["requests"]
    assert len(searches) == 3 and len(calls) == 1 and len(writes) == 5
