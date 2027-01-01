"""仅流式展示回复文本，最终校验通过才发送操作卡片。"""

import json
import re
from threading import Event

import anyio
from fastapi.responses import StreamingResponse
from pydantic_core import from_json

from app.core.exceptions import BusinessError, fail
from app.infrastructure.database.session import Sessions
from app.modules.llm.gateway import check_echo
from app.modules.user.model import Account

from . import discussion


def respond(owner, key, version, data, secret):
    stopped = Event()

    async def events():
        tx, rx = anyio.create_memory_object_stream(16)

        def emit(item):
            if stopped.is_set():
                fail(409, "CANCELLED", "已停止生成")
            anyio.from_thread.run(tx.send, json.dumps(item, ensure_ascii=False) + "\n")

        def run():
            last = ""

            def partial(content):
                nonlocal last
                if stopped.is_set():
                    fail(409, "CANCELLED", "已停止生成")
                text = (
                    content.strip().removeprefix("```json").removeprefix("```").strip()
                )
                if not re.match(r'^\{\s*"reply"\s*:', text):
                    return
                try:
                    value = from_json(text, allow_partial="trailing-strings").get(
                        "reply"
                    )
                except ValueError:
                    return
                if isinstance(value, str):
                    check_echo(value, secret)
                    # 保留可能尚未完全到达的密钥前缀。
                    safe = value[: -len(secret)]
                    if safe != last:
                        emit({"partial": safe})
                        last = safe

            try:
                with Sessions() as session:
                    user = session.get(Account, owner)
                    result = discussion.send(
                        session, user, key, version, data, secret, partial, stopped
                    )
                    emit({"result": result})
            except BusinessError as error:
                if not stopped.is_set():
                    emit({"error": error.message})
            except Exception:  # noqa: BLE001  流式响应只展示可公开的错误
                if not stopped.is_set():
                    emit({"error": "生成中断，请核对历史记录与用量"})
            finally:
                anyio.from_thread.run(tx.aclose)

        async with anyio.create_task_group() as group:
            group.start_soon(anyio.to_thread.run_sync, run)
            try:
                async with rx:
                    async for line in rx:
                        yield line
            finally:
                stopped.set()

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )
