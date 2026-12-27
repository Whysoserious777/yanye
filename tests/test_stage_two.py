"""第二阶段固定响应验收，可选真实学术来源。"""

import json
import os

import pytest
from test_stage_one import pdf, signup, success, upload, used


def fixture_hit(api, auth, monkeypatch):
    from app.modules.search import service as search

    def fake(args):
        assert set(args) == {"query", "sources", "year_range", "language", "limit"}
        return {
            "request_id": "fixture",
            "items": [
                {
                    "source": "arxiv",
                    "source_id": "test-paper",
                    "title": "测试题录",
                    "open_pdf_url": "https://arxiv.org/pdf/example",
                    "landing_url": "https://arxiv.org/abs/example",
                }
            ],
            "statuses": [
                {"source": "openalex", "status": "timeout"},
                {"source": "arxiv", "status": "ok"},
            ],
        }

    monkeypatch.setattr(search, "agent_search", fake)
    result = success(api.post("search", json={"query": "文献"}, headers=auth))
    assert result["statuses"][0]["status"] == "timeout"
    return result["items"][0]


def test_saved_on_overflow(api, monkeypatch):
    from app.infrastructure import http as outbound
    from app.modules.storage import service as storage

    a = signup(api, "采集测试")
    b = signup(api, "采集隔离")
    hit = fixture_hit(api, a, monkeypatch)
    monkeypatch.setattr(storage, "STORAGE_LIMIT", 30_000_000)
    success(upload(api, a, pdf(size=20_000_000)))
    monkeypatch.setattr(outbound, "request", lambda *_: pdf(size=15_000_000))
    assert api.post("search/save", json=hit, headers=b).status_code == 409
    assert (
        api.post(
            "search/save", json={**hit, "open_pdf_url": "https://localhost"}, headers=a
        ).status_code
        == 409
    )
    result = success(api.post("search/save", json=hit, headers=a))
    assert result["download_status"] == "QUOTA_EXCEEDED"
    assert used(api, a) == 20_000_000
    assert result["paper"]["links"] and not result["paper"]["current_version_id"]
    pid = result["paper"]["id"]
    monkeypatch.setattr(outbound, "request", lambda *_: pdf(size=1024))
    assert api.post(f"papers/{pid}/fetch", headers=b).status_code == 404
    saved = success(api.post(f"papers/{pid}/fetch", headers=a))
    assert saved["paper"]["current_version_id"]
    assert (
        success(api.post("search/save", json=hit, headers=a))["download_status"]
        == "existing"
    )
    assert used(api, a) == 20_001_024


@pytest.mark.parametrize(
    "url",
    [
        "http://example.com",
        "https://127.0.0.1",
        "https://10.0.0.1",
        "https://[::1]",
        "https://192.168.150.101",
        "https://token@example.com",
        "https://example.com/?key=x",
    ],
)
def test_reject_url(api, url):
    from app.infrastructure import http as outbound

    with pytest.raises(outbound.ExternalError):
        outbound.validate_url(url, base=True)


def test_paid_calls(api, monkeypatch, caplog):
    from app.infrastructure import http as outbound
    from app.infrastructure.database.session import Sessions
    from app.modules.llm.model import ModelCall
    from sqlalchemy import select

    auth = signup(api, "费用测试")
    other = signup(api, "费用隔离")
    calls = []
    key = "mock-model-key-123456"
    headers = {**auth, "X-Model-Key": key}

    def fake(url, limit, **kwargs):
        assert kwargs["key"] == key
        calls.append(url)
        content = [
            "OK",
            '{"query":"review","year_range":[2020,null],"language":"en"}',
            '{"items":[{"index":0,"relevance":"中","reason":"仅依据标题"}]}',
        ][len(calls) - 1]
        return json.dumps(
            {
                "usage": {"total_tokens": 123},
                "choices": [{"message": {"content": content}}],
            }
        ).encode()

    monkeypatch.setattr(outbound, "request", fake)
    config = {
        "name": "验收",
        "model": "demo",
        "base_url": "https://example.com/v1",
        "provider": "custom",
    }
    profile = success(api.post("models", json=config, headers=auth))
    pid = profile["id"]
    settings = {"main_profile_id": pid, "fee_mode": "custom", "threshold": 1}
    assert api.put("models/settings", json=settings, headers=auth).status_code == 409
    assert api.put("models/settings", json=settings, headers=other).status_code == 404
    assert (
        api.post(
            f"models/{pid}/test", headers=headers, json={"revision": 2}
        ).status_code
        == 409
    )
    assert not calls
    success(api.post(f"models/{pid}/test", headers=headers, json={"revision": 1}))
    success(api.put("models/settings", json=settings, headers=auth))
    hit = fixture_hit(api, auth, monkeypatch)
    for kind in ["expand", "screen"]:
        body = {
            "kind": kind,
            "profile_id": pid,
            "revision": 1,
            "query": "综述",
            "items": [hit] if kind == "screen" else [],
        }
        before = len(calls)
        p = success(api.post("search/preview", json=body, headers=auth))
        assert p["requires_confirmation"]
        body["preview_id"] = p["preview_id"]
        path = "search/" + kind
        assert api.post(path, json=body, headers=headers).status_code == 409
        body["confirmed"] = True
        assert (
            api.post(
                path, json={**body, "query": "已修改"}, headers=headers
            ).status_code
            == 409
        )
        assert len(calls) == before
        success(api.post(path, json=body, headers=headers))
        assert api.post(path, json=body, headers=headers).status_code == 409
        assert len(calls) == before + 1
        success(
            api.put(
                "models/settings",
                json={**settings, "threshold": p["estimated_tokens"]},
                headers=auth,
            )
        )
        assert not success(api.post("search/preview", json=body, headers=auth))[
            "requires_confirmation"
        ]
        success(api.put("models/settings", json=settings, headers=auth))
    with Sessions() as db:
        assert (
            list(db.scalars(select(ModelCall.tokens).where(ModelCall.model == "demo")))
            == [123] * 3
        )
    assert key not in caplog.text + api.get("models", headers=auth).text


@pytest.mark.skipif(os.getenv("LIVE_SEARCH") != "1", reason="显式启用真实学术来源")
def test_live_search(api):
    auth = signup(api, "联机检索测试")
    result = success(
        api.post(
            "search",
            json={"query": "quantum computing", "limit": 6, "year_range": [None, None]},
            headers=auth,
        )
    )
    print(result["statuses"])
    assert result["items"]
    paper = next(
        item
        for item in result["items"]
        if item["open_pdf_url"] and item["source"] == "arxiv"
    )
    saved = success(api.post("search/save", json=paper, headers=auth))
    print(paper["title"], saved["message"], saved["paper"]["size_bytes"])
    assert saved["paper"]["current_version_id"]
