"""修复项回归：开发签名密钥、模型配置生命周期与短密钥回显误报。"""

import json
from concurrent.futures import ThreadPoolExecutor

from test_stage_one import signup, success


def test_dev_signing_key_is_shared(api, tmp_path):
    from app.core.config import load_or_create_dev_key

    path = tmp_path / "jwt-signing-key"
    with ThreadPoolExecutor(max_workers=8) as pool:
        keys = list(pool.map(lambda _: load_or_create_dev_key(path), range(8)))
    assert len(set(keys)) == 1
    assert len(keys[0].encode()) >= 32
    assert load_or_create_dev_key(path) == keys[0]


def test_profile_lifecycle_and_file_limit(api, monkeypatch):
    from app.infrastructure import http as outbound

    owner = signup(api, "模型配置管理")
    other = signup(api, "模型配置隔离")
    assert success(api.get("me", headers=owner))["max_file_bytes"] == 30_000_000

    created = success(
        api.post(
            "models",
            headers=owner,
            json={
                "name": "待修改",
                "provider": "custom",
                "base_url": "https://example.com/v1",
                "model": "demo",
            },
        )
    )
    pid = created["id"]
    updated = success(
        api.patch(
            f"models/{pid}",
            headers=owner,
            json={
                "name": "已修改",
                "provider": "custom",
                "base_url": "https://example.com/v2",
                "model": "demo-2",
                "revision": created["revision"],
            },
        )
    )
    assert updated["name"] == "已修改"
    assert updated["model"] == "demo-2"
    assert updated["revision"] == created["revision"] + 1
    assert not updated["tested"]
    assert (
        api.delete(f"models/{pid}", params={"revision": 1}, headers=owner).status_code
        == 409
    )
    assert (
        api.delete(
            f"models/{pid}", params={"revision": updated["revision"]}, headers=other
        ).status_code
        == 404
    )

    monkeypatch.setattr(
        outbound,
        "request",
        lambda *_, **__: b'{"choices":[{"message":{"content":"OK"}}]}',
    )
    success(
        api.post(
            f"models/{pid}/test",
            headers={**owner, "X-Model-Key": "test-key"},
            json={"revision": updated["revision"]},
        )
    )
    settings = {
        "main_profile_id": pid,
        "bindings": {},
        "fee_mode": "default",
        "threshold": 50000,
    }
    success(api.put("models/settings", headers=owner, json=settings))
    blocked = api.delete(
        f"models/{pid}", params={"revision": updated["revision"]}, headers=owner
    )
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "PROFILE_IN_USE"

    success(
        api.put(
            "models/settings",
            headers=owner,
            json={**settings, "main_profile_id": None},
        )
    )
    assert success(
        api.delete(
            f"models/{pid}", params={"revision": updated["revision"]}, headers=owner
        )
    )["ok"]
    assert all(
        item["id"] != pid for item in success(api.get("models", headers=owner))["items"]
    )


def test_short_model_key_not_treated_as_reflection(api, monkeypatch):
    from app.infrastructure import http as outbound

    owner = signup(api, "短密钥测试")
    profile = success(
        api.post(
            "models",
            headers=owner,
            json={
                "name": "短密钥",
                "provider": "custom",
                "base_url": "https://example.com/v1",
                "model": "key-probe",
            },
        )
    )
    pid = profile["id"]
    echo_key = "provider-key-echo-123456"

    def reply(url, limit, **kwargs):
        key = kwargs["key"]
        if json.loads(kwargs["data"])["messages"][0]["content"] == "Reply with OK.":
            content = "OK"
        elif key == "a":
            content = '{"query":"review","year_range":[2020,null],"language":"en"}'
        elif key in (echo_key, "test-key", "query"):
            content = json.dumps(
                {"query": key, "year_range": [2020, None], "language": "en"}
            )
        else:
            content = "OK"
        return json.dumps({"choices": [{"message": {"content": content}}]}).encode()

    monkeypatch.setattr(outbound, "request", reply)
    success(
        api.post(
            f"models/{pid}/test",
            headers={**owner, "X-Model-Key": "test-key"},
            json={"revision": profile["revision"]},
        )
    )
    success(
        api.put(
            "models/settings",
            headers=owner,
            json={
                "main_profile_id": pid,
                "bindings": {},
                "fee_mode": "default",
                "threshold": 50000,
            },
        )
    )
    body = {
        "kind": "expand",
        "profile_id": pid,
        "revision": profile["revision"],
        "query": "综述",
        "items": [],
    }
    for key, status, accepted in [
        ("a", 200, True),
        ("test-key", 502, False),
        ("query", 502, False),
        (echo_key, 502, False),
    ]:
        preview = success(api.post("search/preview", json=body, headers=owner))
        response = api.post(
            "search/expand",
            headers={**owner, "X-Model-Key": key},
            json={
                **body,
                "preview_id": preview["preview_id"],
                "confirmed": False,
            },
        )
        assert response.status_code == status
        if accepted:
            assert response.json()["query"] == "review"
        else:
            assert response.json()["code"] == "INCOMPATIBLE"


def test_deepseek_payload_and_truncated_output(api, monkeypatch):
    from app.infrastructure import http as outbound
    from app.infrastructure.database.session import Sessions
    from app.modules.llm.model import ModelCall
    from sqlalchemy import select

    owner = signup(api, "模型请求适配")
    payloads = []
    state = {"truncated": False}

    def reply(url, limit, **kwargs):
        payloads.append(json.loads(kwargs["data"]))
        return json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "length" if state["truncated"] else "stop",
                        "message": {"content": "" if state["truncated"] else "OK"},
                    }
                ],
                "usage": {"total_tokens": 7},
            }
        ).encode()

    monkeypatch.setattr(outbound, "request", reply)
    profiles = {}
    for provider, model in [("deepseek", "deepseek-probe"), ("custom", "custom-probe")]:
        profiles[provider] = success(
            api.post(
                "models",
                headers=owner,
                json={
                    "name": provider,
                    "provider": provider,
                    "base_url": "https://api.deepseek.com/v1"
                    if provider == "deepseek"
                    else "https://example.com/v1",
                    "model": model,
                },
            )
        )
    headers = {**owner, "X-Model-Key": "adapter-probe-key"}
    for provider in ("deepseek", "custom"):
        success(
            api.post(
                f"models/{profiles[provider]['id']}/test",
                headers=headers,
                json={"revision": 1},
            )
        )
    assert payloads[0]["thinking"] == {"type": "disabled"}
    assert "thinking" not in payloads[1]

    state["truncated"] = True
    response = api.post(
        f"models/{profiles['deepseek']['id']}/test",
        headers=headers,
        json={"revision": 1},
    )
    assert response.status_code == 502
    assert response.json()["code"] == "OUTPUT_TRUNCATED"
    with Sessions() as db:
        statuses = list(
            db.scalars(
                select(ModelCall.status)
                .where(ModelCall.model == "deepseek-probe")
                .order_by(ModelCall.created_at)
            )
        )
    assert statuses == ["ok", "OUTPUT_TRUNCATED"]
