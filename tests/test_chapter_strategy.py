"""章节分工与中英文选材策略回归。"""

import pytest
from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import chapter_strategy as strategy
from app.modules.manuscript import writing_units as units


@pytest.mark.parametrize(
    ("title", "role"),
    [
        ("前言", "intro"),
        ("1. Introduction", "intro"),
        ("方法综述", "review"),
        ("Related Work", "review"),
        ("架构设计", "method"),
        ("Methodology", "method"),
        ("实验结果与讨论", "experiment"),
        ("Results and Discussion", "experiment"),
        ("Ablation Study", "experiment"),
        ("局限性与展望", "discussion"),
        ("Conclusions", "discussion"),
        ("附录", "general"),
    ],
)
def test_classify(title, role):
    assert units.role(title) == role
    assert flow.broad(title) == (role in {"review", "intro"})
    if role == "experiment":
        assert "基线" in flow.focus_rule(title)
        assert units.policy(title, 50) == (20, 8, 1)


@pytest.mark.parametrize(
    "rows",
    [
        [
            "算法步骤",
            "输入与假设",
            "实验设置和数据集",
            "准确率为 90%",
            "局限性",
            "背景与动机",
        ],
        [
            "Algorithm steps",
            "Input assumptions",
            "Baseline dataset",
            "Accuracy 90%",
            "Limitations",
            "Background motivation",
        ],
    ],
)
def test_selection(rows):
    hits = [
        {"paper": n, "text": s} for n, s in zip([1, 1, 2, 2, 3, 4], rows, strict=True)
    ]

    def choose(role, n=2):
        return [h["paper"] for h in units.choose(hits, "", n, [], 0, category=role)]

    assert choose("method") == [1, 1]
    assert choose("experiment") == [2, 2]
    assert choose("discussion", 1) == [3]
    assert choose("intro", 1) == [4]
    assert len(set(choose("review", 4))) == 4
    hits.append({"paper": 5, "text": "federated optimization"})
    assert (
        units.choose(hits, "federated optimization", 1, [], 0, category="method")[0][
            "paper"
        ]
        == 5
    )


def test_experiment_sources():
    for kind, materials, expected in [
        ("review", [], "只归纳原文实验"),
        ("empirical", [], "没有选入用户材料"),
        ("empirical", [{"cells": [["loss", 0.2]]}], "实测记录"),
    ]:
        ctx = {
            "papers": [],
            "kind": kind,
            "materials": materials,
            "language": "en",
            "chapters": [{"title": "Results and Discussion", "focus": "evaluation"}],
        }
        prompts = []

        def write(data, prompts=prompts):
            prompts.append(data)
            return {"text": "Results"}

        result = flow.run(ctx, 0, [], {"goals": [{}]}, None, None, None, write)
        assert result["category"] == "experiment"
        assert expected in prompts[0]["priority"]
        assert prompts[0]["materials"] == materials
        assert prompts[0]["unit"]["measure"] == "words"
    assert "不能" in strategy.instruction("method", {})
