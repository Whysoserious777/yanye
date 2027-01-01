"""第五阶段审查回归，使用隔离账号和模拟响应。"""

import json
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from test_reading import setup_model
from test_stage_one import signup, success


def test_detached_reference_and_abstracts(api, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.manuscript import editor
    from app.modules.manuscript.model import Manuscript

    auth = signup(api, "r" + uuid4().hex[:10])
    project = success(api.post("projects", headers=auth, json={"title": "题录恢复"}))[
        "id"
    ]
    key = success(
        api.post(
            f"projects/{project}/manuscripts",
            headers=auth,
            json={"title": "原稿", "kind": "empirical", "language": "zh"},
        )
    )["id"]
    base = "manuscripts/" + key
    pid, other = str(uuid4()), str(uuid4())
    with Sessions.begin() as db:
        draft = db.get(Manuscript, key)
        draft.papers = [pid, other]
        draft.doc_json = [{"title": "方法", "text": "正文[1][2]"}]
        editor.archive_paper(
            db,
            SimpleNamespace(
                id=pid,
                owner_id=draft.owner_id,
                title="留存论文",
                authors="甲",
                year=2020,
                venue="期刊",
                doi=None,
            ),
        )
    meta = success(api.get(base + "/editor", headers=auth))
    assert set(meta["detached"]) == {pid, other}
    assert meta["references"][pid]["title"] == "留存论文"
    result = {
        "zh": "中文内容",
        "en": "English abstract",
        "zh_keywords": "甲；乙",
        "en_keywords": "one; two",
    }

    def respond(prompt):
        assert "正文[1][2]" in prompt
        return json.dumps(result)

    headers, _, calls = setup_model(api, auth, monkeypatch, respond)

    def at(n):
        return {**headers, "If-Match": str(n)}

    payload = {
        "title": "方法",
        "nodes": [{"kind": "paragraph", "text": "正文[1][2]"}],
        "sources": [pid, other],
    }
    assert (
        api.put(
            base + "/chapters/1",
            headers=at(2),
            json=dict(payload, sources=[pid, str(uuid4())]),
        ).status_code
        == 422
    )
    success(api.put(base + "/chapters/1", headers=at(2), json=payload))
    success(
        api.put(
            base + "/references/" + other,
            headers=at(3),
            json={"title": "补录论文", "author": "乙", "year": 2021},
        )
    )
    url = base + "/abstracts"
    p = success(api.post(url + "/preview", headers=at(4)))
    data = {"preview_id": p["preview_id"], "confirmed": True}
    assert success(api.post(url + "/generate", headers=at(4), json=data)) == result
    assert api.post(url + "/generate", headers=at(4), json=data).status_code == 409
    assert len(calls) == 2 and calls[0] == "Reply with OK."
    assert not success(api.get(base + "/editor", headers=auth))["front_matter"]
    success(api.put(url, headers=at(4), json=result))
    assert api.put(url, headers=at(4), json=result).status_code == 409
    version = success(
        api.post(base + "/revisions", headers=at(5), json={"name": "双语版"})
    )
    for fmt in ["docx", "pdf", "latex", "md"]:
        r = api.post(base + "/export", headers=at(5), json={"format": fmt})
        assert r.status_code == 200, r.content[:250]
    assert all(
        t in r.content.decode() for t in [*result.values(), "留存论文", "补录论文"]
    )
    success(api.put(url, headers=at(5), json={"zh": "其他版本"}))
    with Sessions.begin() as db:
        draft = db.get(Manuscript, key)
        draft.archived_refs = {}
        assert editor.catalog(db, draft)[other]["title"] == "补录论文"
        assert (
            editor.revision(
                db, SimpleNamespace(id=draft.owner_id), draft, version["id"]
            ).content["front_matter"]
            == result
        )

    success(
        api.post(
            "revisions/" + version["id"] + "/restore",
            headers=at(6),
            json={"confirmed": True},
        )
    )
    assert success(api.get(base + "/editor", headers=auth))["front_matter"] == result


def test_timezone_offset():
    from app.modules.manuscript.generation import utc_time

    stamp = datetime(2026, 1, 1, 8, tzinfo=timezone(timedelta(hours=8)))
    assert utc_time(stamp) == datetime(2026, 1, 1, tzinfo=UTC)
    assert utc_time(datetime(2026, 1, 1)) == utc_time(stamp)


def test_stream_usage_and_errors(monkeypatch):
    from app.infrastructure import http
    from app.modules.llm import gateway

    conn = MagicMock()
    response = conn.getresponse.return_value.__enter__.return_value
    response.status = 200
    response.length = None
    monkeypatch.setattr(http, "PublicConnection", lambda *a, **kw: conn)
    profile = SimpleNamespace(
        provider="deepseek", model="mock", base_url="https://api.deepseek.com"
    )

    def call(raw):
        response.read1.side_effect = [raw, b""]
        return gateway.chat(
            profile=profile,
            api_key="dummy",
            messages=[],
            max_tokens=20,
            timeout=3,
            on_text=lambda _: None,
        )

    raw = b'data: {"choices":[{"delta":{"content":"hello"},"finish_reason":"stop"}]}\n'
    assert (
        call(
            raw
            + b'data: {"choices":[],"usage":{"prompt_tokens":2,"completion_tokens":3}}\n'
        ).total_tokens
        == 5
    )
    assert json.loads(conn.request.call_args.args[2])["stream_options"]["include_usage"]
    assert call(raw).total_tokens is None
    with pytest.raises(http.ExternalError) as exc:
        call(b"data: broken\n")
    assert exc.value.code == "INCOMPATIBLE"


def test_stale_draft_explains_outcome(monkeypatch):
    """资料变化后无法续写时，提示须说明剩余章节无法生成及出路。"""

    from app.core.exceptions import BusinessError
    from app.modules.manuscript import generation

    monkeypatch.setattr(
        generation, "snapshot", lambda db, user, draft: (None, {}, "changed")
    )
    draft = SimpleNamespace(lock_version=2, doc_json=[{}])
    job = SimpleNamespace(payload_digest="old", research={"version": 1}, completed=1)
    with pytest.raises(BusinessError) as exc:
        generation.check(None, None, draft, job)
    assert (exc.value.status, exc.value.code) == (409, "STALE_DRAFT")
    assert "无法继续生成剩余章节" in exc.value.message
    assert "新建文稿" in exc.value.message
