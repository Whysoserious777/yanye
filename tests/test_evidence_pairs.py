from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import evidence_pairs


def test_pair_validation():
    hits = [{"paper": 1}, {"paper": 1}, {"paper": 2}]
    p = {"unit": 1, "left": 1, "right": 3, "kind": "time"}
    bad = [
        None,
        dict(p, left=True),
        dict(p, unit=0),
        dict(p, right=2),
        dict(p, right=4),
        dict(p, kind=[]),
    ]
    assert not evidence_pairs.validate(bad, hits, 2)
    assert evidence_pairs.validate([p, dict(p, unit=2, left=3, right=1)], hits, 2) == [
        {"unit": 1, "refs": [1, 3], "kind": "time"}
    ]


def test_compare_after_supplement_and_resume():
    ctx = {
        "papers": [{"title": "Older", "year": 2019}, {"title": "Newer", "year": 2025}],
        "chapters": [{"title": "研究现状", "focus": "1800字"}],
        "direction": {"text": "Accuracy"},
    }
    plan = {"goals": [{"query": "accuracy"}]}
    n = flow.chapter_limit("研究现状", 2)
    hits = [{"paper": 1, "text": f"accuracy {i}"} for i in range(n - 2)] + [
        {"paper": 1, "text": "accuracy 80% on A"},
        {"paper": 2, "text": "accuracy 70% on B"},
    ]
    saves, writes, calls = [], [], []

    def search(q, only=None):
        if only:
            assert only == {2}
            return [{"paper": 2, "text": "dataset B"}]
        return hits

    def assess(prompt, limit):
        calls.append(limit)
        assert '"year":2019' in prompt and '"year":2025' in prompt
        return {
            "requests": [{"query": "dataset", "paper": 2}],
            "pairs": [{"unit": 2, "left": n - 1, "right": n, "kind": "conditions"}],
        }

    def write(data):
        writes.append(data)
        assert all("_ref" not in h for h in data["evidence"])
        return {"text": "正文"}

    args = (ctx, 0, [], plan, None, search, assess, write)
    result = flow.run(*args, checkpoint=saves.append)
    assert result["pool_size"] == n
    assert "check_pair" not in writes[0]
    assert writes[1]["check_pair"] == {"kind": "conditions", "papers": [1, 2]}
    assert writes[1]["evidence"][:2] == hits[-2:]
    refs = result["audit"][1]["pair"]["refs"]
    assert [result["hits"][i - 1] for i in refs] == hits[-2:]
    assert flow.run(*args, resume=saves[0])["audit"] == result["audit"]
    assert calls == [flow.ASSESS]


def test_budget_cannot_substitute_another_passage():
    data, kept = flow.allocate(
        {"check_pair": {"papers": [1, 2]}},
        [
            {"paper": 1, "text": "长" * 100000},
            {"paper": 1, "text": "other"},
            {"paper": 2, "text": "ok"},
        ],
    )
    assert len(kept) == 2 and "check_pair" not in data
