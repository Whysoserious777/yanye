from app.modules.manuscript import personal


def test_cell_and_units():
    item = {
        "name": "隐藏文件名",
        "revision": 3,
        "role": "experiment",
        "mapping": {"sheet": "test", "metric": "latency", "unit": "ms"},
        "cells": [
            {"cell": f"B{i}", "value": None if i == 43 else "0"} for i in range(2, 65)
        ],
    }
    rows = personal.select(
        lambda: [item],
        ["时延", "其他"],
        {"query": "speed", "material_queries": ["B42", "other"]},
        {"title": "结果", "focus": "分析"},
        "experiment",
    )
    row = rows[0][0]
    assert row["unit"] == "ms" and row["metric"] == "latency"
    assert row["cells"][4:6] == [
        {"cell": "B42", "value": "0"},
        {"cell": "B43", "value": None},
    ]
    assert not rows[1]


def test_personal_budget_and_scope():
    items = [
        {
            "name": str(i),
            "role": "idea",
            "revision": i,
            "segments": [
                {"page": j, "text": "校准误差" if j == 29 else "无关内容"}
                for j in range(1, 30)
            ],
        }
        for i in range(1, 10)
    ]
    rows = personal.select(
        lambda: items,
        ["校准", "sampling"],
        {"query": "metrics"},
        {"title": "Discussion", "focus": "limitations"},
        "discussion",
    )
    assert len(rows[0]) == 4 and all("29 页" in r["location"] for r in rows[0])
    assert not rows[1]


def test_chinese_and_english_materials():
    items = [
        {
            "role": "idea",
            "name": "甲",
            "revision": 1,
            "text": "Predicted latency reduction 80%",
        },
        {
            "role": "experiment",
            "name": "乙",
            "revision": 1,
            "text": "前言" * 3000 + "缓存时延由100毫秒降至90毫秒",
        },
    ]
    for topic in ["实验结果", "Results"]:
        rows = personal.select(
            lambda: items,
            [topic],
            {"query": "measurement", "material_queries": ["缓存时延", "latency"]},
            {"title": topic, "focus": topic},
            "experiment",
        )[0]
        assert {r["role"] for r in rows} == {"idea", "experiment"}
        assert any("100毫秒" in r["text"] for r in rows)
