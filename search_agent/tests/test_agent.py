import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import agent.app as agent_app
from agent.app import app
from agent.search import Paper, Search, collect, merge


def query(**changes):
    return {
        "request_id": "sample",
        "query": "示例",
        "sources": ["openalex", "arxiv"],
        **changes,
    }


def rpc(**changes):
    return {
        "jsonrpc": "2.0",
        "method": "message/send",
        "id": 123,
        "params": {
            "message": {
                "role": "user",
                "kind": "message",
                "messageId": "msg",
                "parts": [{"kind": "data", "data": query(**changes)}],
            }
        },
    }


def response(client, **changes):
    body = client.post("/", json=rpc(**changes)).json()
    assert body["id"] == 123 and body["result"]["role"] == "agent"
    return body["result"]["parts"][0]["data"]


def test_stdio_and_aggregation(monkeypatch):
    # 真实启动同仓 MCP 子进程，仅上游数据采用固定样例。
    monkeypatch.setenv("SEARCH_MCP_FIXTURE", "1")
    with TestClient(app) as client:
        assert (
            client.get("/.well-known/agent-card.json").json()["protocolVersion"]
            == "0.3.0"
        )
        assert client.get("/health").json()["status"] == "ok"
        first = response(client, year_range=[2024, None], language="en")
        assert first["request_id"] == "sample"
        assert len(first["items"]) == 3
        merged, a, b = first["items"]
        assert len(merged["links"]) == 2 and merged["citation_count"] == 1
        assert (
            a["possible_duplicate"] and b["possible_duplicate"] and a["doi"] != b["doi"]
        )
        assert first["statuses"][1]["message"]

        filtered = response(client, language="zh", year_range=[None, 2024])
        assert len(filtered["items"]) == 2
        first_zh = response(client, language="zh", sources=["arxiv"], limit=1)
        assert first_zh["items"][0]["language"] == "zh"
        assert all(
            p["language"] == "zh" and p["year"] == 2024 for p in filtered["items"]
        )
        empty = response(client, year_range=[2026, 2026])
        assert empty["items"] == []
        assert all(s["status"] == "ok" and s["count"] == 0 for s in empty["statuses"])


@pytest.mark.parametrize(
    "changes",
    [
        {"sources": ["google"]},
        {"sources": ["arxiv", "arxiv"]},
        {"query": "  "},
        {"year_range": [2024, 2020]},
        {"limit": 51},
        {"api_key": "secret"},
        {"file": "secret"},
        {"language": "unknown"},
    ],
)
def test_reject_invalid_params(changes):
    result = TestClient(app).post("/", json=rpc(**changes)).json()
    assert result["error"]["code"] == -32602 and "secret" not in str(result)


def test_rpc_errors():
    client = TestClient(app)
    assert (
        client.post("/", json={**rpc(), "method": "tools/call"}).json()["error"]["code"]
        == -32601
    )
    assert (
        client.post(
            "/", json=rpc(), headers={"Origin": "https://example.invalid"}
        ).json()["error"]["code"]
        == -32600
    )
    assert (
        client.post(
            "/", content="{", headers={"Content-Type": "application/json"}
        ).json()["error"]["code"]
        == -32700
    )


def test_cross_source_doi_and_same_source_id():
    paper = Paper(
        source="openalex",
        source_id="id",
        title="标题",
        doi="https://doi.org/10.0000/Test",
    )
    copy = Paper(source="openalex", source_id="id", title="标题")
    other = Paper(
        source="arxiv",
        source_id="id",
        title="标题",
        doi="10.0000/test",
        open_pdf_url="https://example.invalid/a.pdf",
    )
    result = merge([[paper, copy], [other]], 1)
    assert len(result) == 1 and result[0].open_pdf_url == other.open_pdf_url
    assert result[0].links == [other.open_pdf_url]
    assert len(merge([[paper, copy]], 10)) == 1


@pytest.mark.parametrize("mode", ["timeout", "failed"])
def test_parallel_partial_failure(mode):
    ready = asyncio.Event()

    async def call_tool(name, arguments):
        if name == "search_openalex":
            assert arguments["language"] == "en"
            await ready.wait()
            item = {
                "title": "示例",
                "source": "openalex",
                "source_id": "abc",
                "language": "en",
            }
            return SimpleNamespace(isError=False, structuredContent={"items": [item]})
        assert name == "search_arxiv" and "language" not in arguments
        ready.set()
        if mode == "timeout":
            await asyncio.sleep(2)
        raise RuntimeError("secret")

    result = asyncio.run(
        collect(
            SimpleNamespace(call_tool=call_tool),
            Search(**query(language="en")),
            timeout=0.1,
        )
    )
    assert [s["status"] for s in result["statuses"]] == ["ok", mode]
    assert len(result["items"]) == 1 and "secret" not in str(result)


def test_all_failed():
    async def call_tool(name, arguments):
        code = "SOURCE_TIMEOUT" if name == "search_arxiv" else "SOURCE_RATE_LIMITED"
        return SimpleNamespace(
            isError=False, structuredContent={"error": code, "items": []}
        )

    result = asyncio.run(
        collect(SimpleNamespace(call_tool=call_tool), Search(**query()))
    )
    assert result["items"] == []
    assert [s["status"] for s in result["statuses"]] == ["failed", "timeout"]


def test_health_maps_ping_timeout(monkeypatch):
    class TimeoutSession:
        async def send_ping(self):
            raise TimeoutError

    @asynccontextmanager
    async def fake_open_mcp():
        yield TimeoutSession()

    monkeypatch.setattr(agent_app, "open_mcp", fake_open_mcp)
    with TestClient(agent_app.app) as client:
        response = client.get("/health")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
