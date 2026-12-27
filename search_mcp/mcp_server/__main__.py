import asyncio
import logging
import os
import time
from typing import Literal
from xml.etree.ElementTree import ParseError

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .adapters import (
    Paper,
    Result,
    arxiv_params,
    openalex_params,
    parse_arxiv,
    parse_openalex,
)

# 请求 URL 包含检索词及可选检索凭据，禁止 HTTP 日志。
logging.getLogger("httpx").disabled = True
logging.getLogger("httpcore").disabled = True
server = FastMCP("thesis-search", log_level="WARNING")
readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=True)
ARXIV_LOCK = asyncio.Lock()
next_arxiv = 0.0
MAX_BYTES = 8 * 1024 * 1024
ENDPOINTS = {
    "openalex": "https://api.openalex.org/works",
    "arxiv": "https://export.arxiv.org/api/query",
}


def fixtures(source):
    samples = [
        (2024, "en", "Visual Indexing of Fictional Herbariums", "shared"),
        (2025, "en", "Retrieval for Fictional Herbariums", source),
        (2024, "zh", "虚构植物标本的检索与分类", "labels-" + source),
        (2025, "zh", "多模态标本索引实验", "index-" + source),
    ]
    papers = []
    for n, (year, lang, title, suffix) in enumerate(samples, 1):
        landing = f"https://example.invalid/{source}/{n}"
        papers.append(
            Paper(
                source=source,
                source_id=f"fixture-{n}",
                year=year,
                title=title,
                authors=["林示例"],
                language=lang,
                doi=f"10.0000/{suffix}",
                abstract="离线测试用虚构题录。"
                if lang == "zh"
                else "Fictional offline sample.",
                landing_url=landing,
                open_pdf_url=None,
                links=[landing],
                citation_count=n if source == "openalex" else None,
            )
        )
    return papers


async def fetch(source, params):
    async with (
        asyncio.timeout(8),
        httpx.AsyncClient(
            timeout=8,
            follow_redirects=False,
            trust_env=False,
            headers={"User-Agent": "ThesisSearch/0.1", "Accept-Encoding": "identity"},
        ) as client,
        client.stream("GET", ENDPOINTS[source], params=params) as response,
    ):
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=65536):
            if len(data) + len(chunk) > MAX_BYTES:
                raise ValueError
            data.extend(chunk)
        return bytes(data)


async def fetch_arxiv(params):
    global next_arxiv
    # 同一 MCP 子进程内最多一个连接，两次请求至少相隔三秒。
    async with asyncio.timeout(10), ARXIV_LOCK:
        await asyncio.sleep(max(0, next_arxiv - time.monotonic()))
        next_arxiv = time.monotonic() + 3
        return await fetch("arxiv", params)


async def search(source, query, limit, start, end, language=None):
    query = " ".join(query.split())
    if (
        not 1 <= len(query) <= 1000
        or not 1 <= limit <= 100
        or any(year is not None and not 1 <= year <= 9999 for year in (start, end))
        or (start and end and start > end)
    ):
        return Result(items=[], error="INVALID_QUERY")
    if os.environ.get("SEARCH_MCP_FIXTURE") == "1":
        rows = [
            p
            for p in fixtures(source)
            if (not start or p.year >= start)
            and (not end or p.year <= end)
            and (not language or language == p.language)
        ]
        return Result(items=rows[:limit])
    try:
        if source == "arxiv":
            if end and end < 1991:
                return Result(items=[])
            try:
                params = arxiv_params(query, limit, start, end)
            except ValueError:
                return Result(items=[], error="INVALID_QUERY")
            items = parse_arxiv(await fetch_arxiv(params))
        else:
            params = openalex_params(
                query, limit, start, end, language, os.getenv("OPENALEX_API_KEY")
            )
            items = parse_openalex(await fetch("openalex", params))
        return Result(items=items[:limit])
    except (TimeoutError, httpx.TimeoutException):
        code = "SOURCE_TIMEOUT"
    except httpx.HTTPStatusError as exc:
        code = {
            400: "INVALID_QUERY",
            401: "SOURCE_AUTH_REQUIRED",
            403: "SOURCE_AUTH_REQUIRED",
            429: "SOURCE_RATE_LIMITED",
        }.get(exc.response.status_code, "SOURCE_UNAVAILABLE")
    except httpx.HTTPError:
        code = "SOURCE_UNAVAILABLE"
    except (
        AttributeError,
        TypeError,
        KeyError,
        ValueError,
        ParseError,
        RecursionError,
        LookupError,
    ):
        code = "SOURCE_INVALID_RESPONSE"
    return Result(items=[], error=code)


@server.tool(annotations=readonly)
async def search_openalex(
    query: str,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
    language: Literal["en", "zh"] | None = None,
) -> Result:
    """检索 OpenAlex 题录，按发表年份和语种过滤，最多一百条。"""
    return await search("openalex", query, limit, year_from, year_to, language)


@server.tool(annotations=readonly)
async def search_arxiv(
    query: str,
    limit: int = 20,
    year_from: int | None = None,
    year_to: int | None = None,
) -> Result:
    """检索 arXiv 预印本，按提交年份过滤，语种为中英文估计值。"""
    return await search("arxiv", query, limit, year_from, year_to)


if __name__ == "__main__":
    server.run(transport="stdio")
