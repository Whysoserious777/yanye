"""仅供隔离的浏览器测试使用，禁止连接真实模型。"""

import os

if not os.environ.get("DATABASE_URL", "").startswith("sqlite:///"):
    raise RuntimeError("请使用独立 SQLite 数据库")

from app.main import app
from app.modules.llm import gateway


def mock(**kwargs):
    assert kwargs["api_key"] == "mock-browser-only"
    prompt = kwargs["messages"][0]["content"]
    if prompt == "Reply with OK.":
        return gateway.ChatResult("OK", "stop", 1, 1, 2)
    if "只判断用户意图" in prompt:
        return gateway.ChatResult('{"route":"outline"}', "stop", 1, 1, 2)
    if "仅返回 JSON" in prompt:
        if "停止测试" not in prompt and "怎么做呢" in prompt:
            assert "讨论章节组织" in prompt
            text = '{"reply":"自动接续"}'
        elif "讨论选题" in prompt or "停止测试" in prompt:
            text = '{"reply":"可以对比不同方法的效果，先整理研究约束和公开数据。","direction":"公开数据与效果比较","plan":{"contribution":"配对控制","validation":"重复试验"}}'
        else:
            text = '{"reply":"新版建议","outline":{"chapters":[{"title":"新背景","focus":"背景"},{"title":"新结论","focus":"结论"}]}}'
        if kwargs.get("on_text"):
            kwargs["on_text"](text)
            if "停止测试" in prompt:
                import time

                time.sleep(1.2)
                kwargs["on_text"](text)
        return gateway.ChatResult(text, "stop", 5, 5, 10)
    assert "准确率" in prompt and "结果.csv" not in prompt
    assert '"value": null' in prompt and '"value": "0"' in prompt
    return gateway.ChatResult(
        '{"chapters":[{"title":"模拟引言","focus":"介绍背景"},{"title":"模拟结论","focus":"待补充"}]}',
        "stop",
        5,
        5,
        10,
    )


gateway.chat = mock
__all__ = ["app"]
