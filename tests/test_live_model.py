"""真实模型付费联调：默认跳过，仅在显式提供 LIVE_MODEL_KEY 时执行三次小请求。"""

import os

import pytest
from test_stage_one import signup, success

pytestmark = pytest.mark.skipif(
    not os.getenv("LIVE_MODEL_KEY"),
    reason="显式设置 LIVE_MODEL_KEY 后才会产生真实模型费用",
)


def test_live_model_connection_expand_and_screen(api, caplog):
    from app.infrastructure.database.session import Sessions
    from app.modules.llm.model import ModelCall
    from app.modules.search.schema import Hit
    from sqlalchemy import select

    key = os.environ["LIVE_MODEL_KEY"]
    model = os.getenv("LIVE_MODEL_MODEL", "deepseek-flash")
    base_url = os.getenv("LIVE_MODEL_BASE_URL", "https://api.deepseek.com/v1")
    provider = os.getenv("LIVE_MODEL_PROVIDER", "deepseek")
    auth = signup(api, "真实模型联调")
    user = success(api.get("me", headers=auth))
    profile = success(
        api.post(
            "models",
            headers=auth,
            json={
                "name": "DeepSeek 真实联调",
                "provider": provider,
                "base_url": base_url,
                "model": model,
            },
        )
    )
    pid = profile["id"]
    revision = profile["revision"]
    credential = {**auth, "X-Model-Key": key}

    tested = success(
        api.post(
            f"models/{pid}/test",
            headers=credential,
            json={"revision": revision},
        )
    )
    assert tested["tested"]
    settings = {
        "main_profile_id": pid,
        "bindings": {},
        "fee_mode": "default",
        "threshold": 50000,
    }
    success(api.put("models/settings", headers=auth, json=settings))

    expand = {
        "kind": "expand",
        "profile_id": pid,
        "revision": revision,
        "query": "请围绕检索增强生成的事实准确性，推荐近五年的英文检索关键词。",
        "items": [],
    }
    estimate = success(api.post("search/preview", headers=auth, json=expand))
    assert not estimate["requires_confirmation"]
    expanded = success(
        api.post(
            "search/expand",
            headers=credential,
            json={
                **expand,
                "preview_id": estimate["preview_id"],
                "confirmed": False,
            },
        )
    )
    assert expanded["query"].strip()
    assert expanded["language"] in {"all", "zh", "en"}

    hit = Hit(
        title="A Synthetic Study of Grounded Question Answering",
        authors=["Example Author"],
        year=2024,
        source="openalex",
        source_id="live-model-check",
        abstract=(
            "We compare retrieval-augmented and closed-book baselines on a synthetic "
            "question answering benchmark. The retrieval baseline improves factual "
            "consistency, but the study does not evaluate a deployed system or user "
            "outcomes."
        ),
        language="en",
    )
    hit.ticket = hit.signature(user["id"])
    screening = {
        "kind": "screen",
        "profile_id": pid,
        "revision": revision,
        "query": "检索增强生成是否提高事实一致性",
        "items": [hit.model_dump()],
    }
    estimate = success(api.post("search/preview", headers=auth, json=screening))
    assert not estimate["requires_confirmation"]
    screened = success(
        api.post(
            "search/screen",
            headers=credential,
            json={
                **screening,
                "preview_id": estimate["preview_id"],
                "confirmed": False,
            },
        )
    )
    assert len(screened["items"]) == 1
    assert screened["items"][0]["index"] == 0
    assert screened["items"][0]["relevance"] in {"高", "中", "低", "暂无法判断"}
    assert screened["items"][0]["reason"].strip()

    with Sessions() as db:
        calls = list(
            db.scalars(select(ModelCall).where(ModelCall.owner_id == user["id"]))
        )
    assert {call.operation for call in calls} == {"test", "expand", "screen"}
    assert all(call.status == "ok" for call in calls)
    assert all(isinstance(call.tokens, int) and call.tokens > 0 for call in calls)
    assert key not in caplog.text
    print("真实模型", model, "扩词", expanded, "筛选", screened["items"][0])
