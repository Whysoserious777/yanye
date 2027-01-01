"""正文质量检查与写作修订。"""

import pytest
from app.core.exceptions import BusinessError
from app.modules.manuscript import length, prose


@pytest.mark.parametrize(
    "phrase",
    [
        "本文以八篇工作为分析对象",
        "所选八篇代表作覆盖上述线索",
        "由此形成八篇代表作的边界",
        "就检索到的八篇代表作而言",
        "The eight representative studies cover these topics.",
        "当前节选不足以说明",
    ],
)
def test_scope(phrase):
    assert prose.issues(phrase, {}, [])
    assert not prose.issues("在不平衡数据条件下，客户端的权重会影响整体目标。", {}, [])


def test_method():
    assert not prose.issues(
        "所选八篇代表性研究均符合纳入条件。", {"title": "系统综述"}, []
    )
    assert prose.issues("本写作单元将说明纳入条件。", {"title": "系统综述"}, [])


def test_repeat():
    claim = "在参与者设备性能存在显著差异的条件下，减少通信轮次并不能保证实际运行时间同比下降"
    assert prose.issues(claim + "[2]。", {}, [{"text": claim + "[1]。"}])
    assert prose.issues(claim + "。" + claim, {}, [])
    assert prose.issues(claim, {"previous": [{"text": claim}]}, [])
    assert not prose.issues(claim, {}, [])
    with pytest.raises(BusinessError):
        prose.check({"text": claim}, {}, [{"text": claim}])


def test_revise():
    data = {"unit": {"number": 1, "total": 1}}
    seen = []

    def write(payload):
        seen.append(payload)
        return {"text": "字" * 100 + ("八篇代表作" if len(seen) == 1 else "")}

    assert length.write_unit(data, write, [], 100, "zh")["text"] == "字" * 100
    assert seen[1]["revision"]["problems"]


def test_old_plan():
    topic = "八篇代表作选择边界"
    original = {
        "chapters": [{"focus": "问题动机，" + topic}],
        "plan": {"goals": [{"topics": [topic]}]},
    }
    revised = prose.writing_plan(original, 0)
    assert topic not in str(revised) and "问题动机" in revised["current"]["focus"]
    assert original["plan"]["goals"][0]["topics"] == [topic]
