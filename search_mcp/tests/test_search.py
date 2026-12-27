import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_server import __main__ as tools
from mcp_server.adapters import abstract, arxiv_params, parse_arxiv, parse_openalex


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setenv("SEARCH_MCP_FIXTURE", "0")
    monkeypatch.setenv("OPENALEX_API_KEY", "test-only")


def test_stdio():
    async def run():
        process = StdioServerParameters(
            command=sys.executable,
            args=["-m", "mcp_server"],
            cwd=Path(__file__).resolve().parents[1],
            env={"SEARCH_MCP_FIXTURE": "1"},
        )
        async with (
            asyncio.timeout(20),
            stdio_client(process) as (stdin, stdout),
            ClientSession(stdin, stdout) as client,
        ):
            await client.initialize()
            discovered = (await client.list_tools()).tools
            assert {tool.name for tool in discovered} == {
                "search_openalex",
                "search_arxiv",
            }
            assert all(tool.annotations.readOnlyHint for tool in discovered)
            args = {"query": "虚构", "limit": 1, "year_from": 2024, "year_to": 2024}
            left, right = await asyncio.gather(
                client.call_tool("search_openalex", {**args, "language": "en"}),
                client.call_tool("search_arxiv", args),
            )
            assert not left.isError and not right.isError
            a, b = left.structuredContent, right.structuredContent
            assert len(a["items"]) == len(b["items"]) == 1
            assert a["items"][0]["doi"] == b["items"][0]["doi"]
            assert a["error"] is None and b["error"] is None

    asyncio.run(run())


def test_openalex(monkeypatch, caplog):
    def handle(request):
        assert request.url.host == "api.openalex.org"
        assert request.url.params["filter"] == (
            "from_publication_date:2020-01-01,to_publication_date:2025-12-31,language:zh"
        )
        assert request.url.params["api_key"] == "test-only"
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "id": "https://openalex.org/W001",
                        "title": "虚构论文",
                        "doi": "https://doi.org/10.0000/ABC",
                        "authorships": [{"author": {"display_name": "小林"}}],
                        "abstract_inverted_index": {"三": [2], "一": [0, 3], "二": [1]},
                        "primary_location": {"landing_page_url": "javascript:void(0)"},
                        "best_oa_location": {
                            "pdf_url": "https://example.invalid/full.pdf"
                        },
                        "cited_by_count": 3,
                        "publication_year": 2024,
                        "language": "zh",
                    }
                ]
            },
        )

    factory = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: factory(transport=httpx.MockTransport(handle), **kw),
    )
    result = asyncio.run(tools.search_openalex("private-query", 1, 2020, 2025, "zh"))
    (paper,) = result.items
    assert paper.authors == ["小林"] and paper.abstract == "一 二 三 一"
    assert paper.doi == "10.0000/abc" and paper.citation_count == 3
    assert paper.open_pdf_url == "https://example.invalid/full.pdf"
    assert paper.landing_url == "https://openalex.org/W001"
    assert "test-only" not in caplog.text and "private-query" not in caplog.text


def test_large_index():
    assert len(abstract({"词" * 10000: list(range(10000)), "一": [10**10]})) == 16000


def test_arxiv():
    params = arxiv_params('"deep learning" OR graph', 10, 2023, 2024)
    assert params["search_query"] == (
        '(all:"deep learning" OR all:"graph") AND submittedDate:[202301010000 TO 202412312359]'
    )
    atom = b"""<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
        <entry><id>http://arxiv.org/abs/2401.00001v2</id>
        <title> An\n Example</title><summary> Test. </summary>
        <author><name>A</name></author><arxiv:doi>10.0000/x</arxiv:doi>
        <published>2024-01-01</published></entry></feed>"""
    (paper,) = parse_arxiv(atom)
    assert paper.source_id == "2401.00001" and paper.title == "An Example"
    assert (
        paper.year == 2024
        and paper.open_pdf_url == "https://arxiv.org/pdf/2401.00001v2"
    )
    assert paper.authors == ["A"] and paper.doi == "10.0000/x"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (302, "SOURCE_UNAVAILABLE"),
        (401, "SOURCE_AUTH_REQUIRED"),
        (429, "SOURCE_RATE_LIMITED"),
        (500, "SOURCE_UNAVAILABLE"),
        (400, "INVALID_QUERY"),
        (200, "SOURCE_INVALID_RESPONSE"),
        (0, "SOURCE_TIMEOUT"),
    ],
)
def test_failure(monkeypatch, status, error):
    async def failed(*args):
        if not status:
            raise httpx.ReadTimeout("do-not-expose")
        response = httpx.Response(
            status,
            request=httpx.Request("GET", "https://example.invalid/?key=secret"),
            content=b"no-json",
        )
        response.raise_for_status()
        return response.content

    monkeypatch.setattr(tools, "fetch", failed)
    result = asyncio.run(tools.search_openalex("q"))
    assert result.model_dump() == {"items": [], "error": error}


def test_invalid():
    assert asyncio.run(tools.search_openalex("q", 101)).error == "INVALID_QUERY"
    assert asyncio.run(tools.search_arxiv(" ", 1)).error == "INVALID_QUERY"
    assert asyncio.run(tools.search_arxiv("q", 1, 2025, 2024)).error == "INVALID_QUERY"
    assert parse_openalex(json.dumps({"results": []})) == []
    with pytest.raises(ValueError):
        parse_arxiv(
            b'<!DOCTYPE feed [<!ENTITY example "untrusted">]><feed>&example;</feed>'
        )
