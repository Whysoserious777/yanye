"""模拟独立审稿与修订失败分支。"""

import pytest
from app.modules.manuscript import chapter_flow as flow
from app.modules.manuscript import unit_review

ISSUE = {
    "issues": [
        {"paragraph": 2, "kind": "逻辑", "reason": "符号相反", "fix": "验算差值"}
    ]
}
DRAFT = {"text": "首段。\n\n错误。", "summary": "原摘要"}
PATCH = {"changes": [{"paragraph": 2, "text": "正确[1]。"}], "summary": "新摘要"}


def review(*answers):
    responses = iter(answers)

    def call(prompt, limit):
        if "盲审" in prompt:
            assert "符号相反" not in prompt
        return next(responses)

    return unit_review.inspect_unit(
        DRAFT,
        {
            "unit": {"minimum": 1, "maximum": 10},
            "previous": [],
            "evidence": [{"paper": 1}],
        },
        [],
        [],
        call,
        flow.optional,
        flow.packed,
        flow.expand_history,
    )


def test_apply():
    result, audit = review(ISSUE, PATCH, {"issues": []})
    assert result == {"text": "首段。\n\n正确[1]。", "summary": "新摘要"}
    assert audit["status"] == "revised" and audit["original"] == DRAFT["text"]


@pytest.mark.parametrize(
    "answers",
    [
        [{}],
        [ISSUE, PATCH, ISSUE, {}],
        [ISSUE, PATCH, {}],
        [ISSUE, {**PATCH, "changes": [{"paragraph": 1, "text": "改错段"}]}],
        [ISSUE, {**PATCH, "changes": [{"paragraph": 2, "text": "越界[2]"}]}],
        [ISSUE, {**PATCH, "changes": [{"paragraph": 2, "text": "超长" * 10}]}],
    ],
)
def test_reject(answers):
    result, audit = review(*answers)
    assert result == DRAFT and audit["status"] == "pending"


def test_two_rounds():
    patch2 = {**PATCH, "changes": [{"paragraph": 2, "text": "再改[1]。"}]}
    result, audit = review(ISSUE, PATCH, ISSUE, patch2, {"issues": []})
    assert audit["original"] == DRAFT["text"] and audit["rounds"] == 2
    assert result["text"] == "首段。\n\n再改[1]。"
    result, audit = review(ISSUE, PATCH, ISSUE, patch2, ISSUE)
    assert result == DRAFT and audit["status"] == "pending"
    assert "再改" in audit["candidate"]


def test_resume_review():
    ctx = {
        "language": "zh",
        "kind": "empirical",
        "requirements": "",
        "direction": {"text": "研究"},
        "chapters": [{"title": "方法", "focus": "比较"}],
        "papers": [],
        "review_units": True,
    }
    plan = {
        "terms": [],
        "thesis": "问题",
        "goals": [{"objective": "研究", "query": "研究", "topics": ["方法"]}],
    }
    progress = []

    def call(prompt, limit):
        if limit == unit_review.EDIT:
            raise TimeoutError
        return ISSUE

    with pytest.raises(TimeoutError):
        flow.run(
            ctx,
            0,
            [],
            plan,
            None,
            None,
            call,
            lambda _: DRAFT,
            checkpoint=progress.append,
        )
    answers = iter(
        [{**PATCH, "changes": [{"paragraph": 2, "text": "新内容。"}]}, {"issues": []}]
    )
    out = flow.run(
        ctx,
        0,
        [],
        plan,
        None,
        None,
        lambda *_: next(answers),
        lambda _: pytest.fail("不应重复生成初稿"),
        resume=progress[-1],
    )
    assert out["result"]["text"] == "首段。\n\n新内容。"
    assert out["audit"][0]["review"]["status"] == "revised"
