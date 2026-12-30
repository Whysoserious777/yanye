"""仅使用模拟响应验证厂商参数、地址和凭据隔离。"""

import json
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    "vendor,base,model,options",
    [
        (
            "deepseek",
            "api.deepseek.com/v1",
            "demo",
            {"max_tokens": 50, "thinking": {"type": "disabled"}},
        ),
        ("openai", "api.openai.com/v1", "demo", {"max_completion_tokens": 50}),
        (
            "qwen",
            "dashscope.aliyuncs.com/compatible-mode/v1",
            "qwen-plus",
            {"max_tokens": 50, "enable_thinking": False},
        ),
        (
            "qwen",
            "ws-demo.cn-beijing.maas.aliyuncs.com/compatible-mode/v1",
            "other",
            {"max_tokens": 50},
        ),
        ("custom", "example.org/v1", "demo", {"max_tokens": 50}),
    ],
)
def test_chat(api, monkeypatch, vendor, base, model, options):
    from app.modules.llm import gateway

    messages = [{"role": "user", "content": "test"}]
    profile = SimpleNamespace(
        provider=vendor, base_url="https://" + base + "/", model=model
    )
    calls = []

    def send(url, limit, *, data, key):
        calls.append(url)
        assert key == "sample"
        assert json.loads(data) == dict(
            model=model, messages=messages, stream=False, **options
        )
        return json.dumps(
            {
                "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
                "usage": {
                    "prompt_tokens": 4,
                    "completion_tokens": 1,
                    "total_tokens": 5,
                },
            }
        ).encode()

    monkeypatch.setattr(gateway.outbound, "request", send)
    result = gateway.chat(
        profile=profile, api_key="sample", messages=messages, max_tokens=50
    )
    assert calls == ["https://" + base + "/chat/completions"]
    assert result == gateway.ChatResult("OK", "stop", 4, 1, 5)


@pytest.mark.parametrize(
    "vendor,base",
    [
        ("openai", "api.openai.com.example.org/v1"),
        ("deepseek", "example.org/v1"),
        ("qwen", "example.org/compatible-mode/v1"),
        ("custom", "example.org/v1/chat/completions"),
    ],
)
def test_mismatch_rejected_before_request(api, monkeypatch, vendor, base):
    from app.modules.llm import gateway

    def unexpected(*args, **kwargs):
        pytest.fail("不应向未授权的地址发送请求")

    monkeypatch.setattr(gateway.outbound, "request", unexpected)
    profile = SimpleNamespace(provider=vendor, base_url="https://" + base, model="demo")
    with pytest.raises(gateway.outbound.ExternalError):
        gateway.chat(profile=profile, api_key="sample", messages=[], max_tokens=50)


def test_echo_values(api):
    from app.modules.llm.gateway import check_echo

    check_echo({"query": "review", "language": "en"}, "query")
    check_echo({"query": "data"}, "a")
    for key in ("a", "test-key", 'x"y\\z', "long-credential-12345"):
        with pytest.raises(ValueError):
            check_echo({"items": [{"reason": "内容 " + key}]}, key)
