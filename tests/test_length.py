"""全文及章节目标、计数与动态预算。"""

import pytest
from app.core.exceptions import BusinessError
from app.modules.manuscript import length


def test_count():
    assert length.count("中文，FedAvg [1, 2]。100 【待补证据】", "zh") == 4
    assert length.count("Client-side data [11] [Evidence needed].", "en") == 2
    assert length.bounds(101) == (86, 202)


def test_allocation():
    ctx = {"chapters": [{}] * 6, "language": "zh"}
    assert length.allocate(ctx, 30000, []) == [5000] * 6
    assert length.allocate(ctx, 20001, [2000] + [None] * 5) == [
        2000,
        3601,
        3600,
        3600,
        3600,
        3600,
    ]
    assert length.allocate(ctx, 0, [1500] + [None] * 5) == [1500] + [None] * 5
    assert length.allocate(dict(ctx, language="en"), 12 * 300, []) == [600] * 6
    for targets in ([100] * 6, [2000], [7500] * 5 + [None]):
        with pytest.raises(BusinessError):
            length.allocate(ctx, 20000, targets)


def test_carry():
    done = []
    for i, n in enumerate([800, 550, 580, 470], 1):
        data = {"unit": {"number": i, "total": 4}}
        result = length.write_unit(
            data, lambda _, n=n: {"text": "字" * n}, done, 2400, "zh"
        )
        if i == 2:
            assert data["unit"]["target"] == 533
        done.append(result)


@pytest.mark.parametrize("size", [84, 85, 115, 150, 200, 201])
def test_limits(size):
    data = {"unit": {"number": 1, "total": 1}}

    def write(_):
        return {"text": "汉" * size}

    if 85 <= size <= 200:
        assert length.write_unit(data, write, [], 100, "zh") == write(data)
    else:
        with pytest.raises(BusinessError):
            length.write_unit(data, write, [], 100, "zh")


def test_english_markers():
    result = length.localize(
        {"text": "Missing【待补证据】.", "summary": "【待补充】"}, "en"
    )
    assert result == {"text": "Missing [Evidence needed].", "summary": "[Pending data]"}
    assert length.count(result["text"], "en") == 1
    assert length.count(result["summary"], "en") == 0
    assert length.localize(result, "zh")["summary"] == "【待补充】"


def test_local_sources_only():
    def write(data):
        if "revision" in data:
            assert data["revision"]["unsupported"] == [7]
            return {"text": "字" * 100 + "[3]"}
        return {"text": "字" * 100 + "[7]"}

    data = {"unit": {"number": 1, "total": 1}, "evidence": [{"paper": 3}]}
    assert length.write_unit(data, write, [], 100, "zh")["text"].endswith("[3]")
