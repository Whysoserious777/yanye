"""显式开启的知识库联调，仅使用合成论文和独立测试集合。"""

import os
from uuid import uuid4

import pytest
from test_parsing import due, start
from test_stage_one import signup, success


@pytest.mark.skipif(
    os.getenv("LIVE_KNOWLEDGE") != "1" or os.getenv("TEST_PG_SCHEMA") != "1",
    reason="显式启用独立 PostgreSQL、Ollama 和 Milvus 联调",
)
def test_live_knowledge(api, paper, monkeypatch):
    from app.modules.knowledge import store, worker
    from app.modules.parsing.worker import tick

    auth, create, _ = paper
    path = create("live-knowledge").replace("/parse", "/index")
    monkeypatch.setattr(store, "NAME", "test_knowledge_" + uuid4().hex)
    print("测试集合", store.NAME)
    job = success(start(api, auth, path, approve=True))
    assert tick()
    due()
    assert tick()
    ticket = worker.claim()
    assert ticket and ticket[0] == job["id"]
    worker.execute(*ticket)
    result = success(api.get(path, headers=auth))
    assert result["state"] == "succeeded", result
    assert result["written"] == 3
    query = {"query": "双栏正文"}
    hits = success(api.post("knowledge/search", headers=auth, json=query))
    assert hits["items"][0]["text"] == "双栏正文"
    assert hits["items"][0]["page_no"] == 2
    other = signup(api, "liveother")
    assert not success(api.post("knowledge/search", headers=other, json=query))["items"]
