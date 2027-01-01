"""统一非流式模型调用。一次请求只发送给用户选择的服务商。"""

import json
import re
from dataclasses import dataclass

from app.infrastructure import http as outbound

from .providers.factory import get_provider


@dataclass(frozen=True)
class ChatResult:
    content: str
    finish_reason: str | None
    input_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None


def _tokens(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def check_echo(value, key):
    # 只检查内容，避免字段名触发误报。极短凭据按独立词匹配。
    if isinstance(value, str):
        if key in value and (
            len(key) >= 4
            or re.search(
                r"(?<![a-zA-Z0-9])" + re.escape(key) + r"(?![a-zA-Z0-9])", value
            )
        ):
            raise ValueError("响应包含凭据")
    elif isinstance(value, list):
        for item in value:
            check_echo(item, key)
    elif isinstance(value, dict):
        for item in value.values():
            check_echo(item, key)


def list_models(provider, base_url, key):
    get_provider(provider).endpoint(base_url)
    raw = outbound.request(base_url.rstrip("/") + "/models", 2_000_000, key=key)
    items = json.loads(raw)["data"]
    if not isinstance(items, list):
        raise TypeError
    ids = set()
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if (
            isinstance(name, str)
            and 0 < len(name) <= 160
            and name.isprintable()
            and name == name.strip()
        ):
            check_echo(name, key)
            ids.add(name)
    if items and not ids:
        raise ValueError
    return sorted(ids)


def chat(
    *,
    profile,
    api_key,
    messages,
    max_tokens,
    translation=False,
    timeout=None,
    on_text=None,
):
    adapter = get_provider(profile.provider)
    url = adapter.endpoint(profile.base_url)
    payload = adapter.payload(profile.model, messages, max_tokens)
    if translation:
        timeout = 600
    if on_text:
        from .streaming import stream_chat

        if profile.provider in ("openai", "deepseek"):
            payload["stream_options"] = {"include_usage": True}
        return stream_chat(url, payload, api_key, timeout, on_text)
    raw = outbound.request(
        url,
        2_000_000,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        key=api_key,
        **({"timeout": timeout} if timeout else {}),
    )
    response = json.loads(raw)
    usage = response.get("usage") or {}
    choice = response["choices"][0]
    reason = choice.get("finish_reason")
    content = (choice.get("message") or {}).get("content")
    if reason == "length" and (not translation or content is None):
        content = ""
    elif not isinstance(content, str) or (not content.strip() and reason != "length"):
        raise ValueError("模型未返回正文")
    return ChatResult(
        content,
        reason,
        _tokens(usage.get("prompt_tokens")),
        _tokens(usage.get("completion_tokens")),
        _tokens(usage.get("total_tokens")),
    )
