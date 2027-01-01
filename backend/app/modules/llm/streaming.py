"""写作窗口复用已有出站连接，每次仅请求一次。"""

import json

from app.infrastructure import http as outbound

from .gateway import ChatResult, _tokens


def stream_chat(url, payload, key, timeout, on_text):
    pending = bytearray()
    parts = []
    usage = {}
    reason = None
    done = False

    def receive(chunk):
        nonlocal reason, done
        pending.extend(chunk)
        while b"\n" in pending:
            line, _, rest = pending.partition(b"\n")
            pending[:] = rest
            if not line.startswith(b"data:"):
                continue
            value = line[5:].strip()
            if value == b"[DONE]":
                done = True
                continue
            if not value:
                continue
            event = json.loads(value)
            usage.update(event.get("usage") or {})
            if not event.get("choices"):
                continue
            choice = event["choices"][0]
            reason = choice.get("finish_reason") or reason
            delta = (choice.get("delta") or {}).get("content")
            if delta:
                parts.append(delta)
                on_text("".join(parts))

    raw = outbound.request(
        url,
        2_000_000,
        data=json.dumps(dict(payload, stream=True), ensure_ascii=False).encode(),
        key=key,
        timeout=timeout,
        on_chunk=receive,
    )
    receive(b"\n")
    # 部分兼容服务即使请求流式，也只返回一个完整响应。
    if not parts and raw.lstrip().startswith(b"{"):
        result = json.loads(raw)
        choice = result["choices"][0]
        parts.append(choice["message"]["content"])
        reason = choice.get("finish_reason")
        usage.update(result.get("usage") or {})
    if done and reason is None and parts:
        reason = "stop"
    if reason is None and parts:
        raise outbound.ExternalError(
            "STREAM_INTERRUPTED", "模型连接提前结束，未收到完整回复，请重新发送"
        )
    if reason not in ("stop", "length") or (not parts and reason != "length"):
        raise ValueError
    if "total_tokens" not in usage and all(
        _tokens(usage.get(k)) is not None
        for k in ("prompt_tokens", "completion_tokens")
    ):
        usage["total_tokens"] = usage["prompt_tokens"] + usage["completion_tokens"]
    return ChatResult(
        "".join(parts),
        reason,
        _tokens(usage.get("prompt_tokens")),
        _tokens(usage.get("completion_tokens")),
        _tokens(usage.get("total_tokens")),
    )
