import asyncio
import re
import unicodedata
from difflib import SequenceMatcher
from itertools import zip_longest
from typing import Annotated, Literal

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from mcp.shared.exceptions import McpError
from pydantic import BaseModel, ConfigDict, Field, model_validator

Source = Literal["openalex", "arxiv"]
Year = Annotated[int, Field(ge=1, le=9999)]
MCP_ERRORS = (
    McpError,
    BrokenResourceError,
    ClosedResourceError,
    EndOfStream,
    RuntimeError,
    OSError,
)
TOOLS = {"openalex": "search_openalex", "arxiv": "search_arxiv"}
FAILURES = {
    "SOURCE_RATE_LIMITED": "来源请求过多，请稍后重试",
    "SOURCE_AUTH_REQUIRED": "来源要求配置平台检索凭据",
    "SOURCE_INVALID_RESPONSE": "来源返回的数据格式异常",
    "INVALID_QUERY": "来源不支持本次检索条件",
}


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    request_id: str = Field(min_length=1, max_length=128)
    query: str = Field(min_length=1, max_length=1000)
    sources: list[Source] = Field(min_length=1, max_length=2)
    year_range: list[Year | None] | None = Field(
        default=None, min_length=2, max_length=2
    )
    language: Literal["en", "zh", "all"] = "all"
    limit: int = Field(default=20, ge=1, le=50)

    @model_validator(mode="after")
    def check_filters(self):
        start, end = self.year_range or [None, None]
        if (start and end and start > end) or len(self.sources) != len(
            set(self.sources)
        ):
            raise ValueError("年份区间或来源无效")
        return self


class Paper(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, strict=True)

    source: Source
    source_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    authors: list[str] = []
    year: Year | None = None
    doi: str | None = None
    abstract: str | None = None
    landing_url: str | None = None
    open_pdf_url: str | None = None
    language: str | None = None
    citation_count: int | None = Field(default=None, ge=0)
    links: list[str] = []
    possible_duplicate: bool = False


def merge(groups: list[list[Paper]], limit: int) -> list[Paper]:
    # 交替取各来源同一名次的记录，避免首个来源占满全部名额。
    by_doi, by_id, merged = {}, {}, []
    source_dois = {
        (p.source, p.source_id): p.doi for group in groups for p in group if p.doi
    }
    for row in zip_longest(*groups):
        for paper in row:
            if not paper:
                continue
            key = (paper.source, paper.source_id)
            doi = re.sub(
                r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)",
                "",
                (paper.doi or source_dois.get(key, "")).casefold(),
            )
            item = by_doi.get(doi) or by_id.get(key)
            if not item:
                item = paper
                merged.append(item)
            if doi:
                by_doi[doi] = item
            by_id[key] = item
            item.doi = item.doi or paper.doi
            item.abstract = item.abstract or paper.abstract
            item.authors = item.authors or paper.authors
            item.open_pdf_url = item.open_pdf_url or paper.open_pdf_url
            item.landing_url = item.landing_url or paper.landing_url
            if item.citation_count is None:
                item.citation_count = paper.citation_count
            urls = [*item.links, *paper.links, paper.landing_url, paper.open_pdf_url]
            item.links = list(dict.fromkeys(url for url in urls if url))

    visible = merged[:limit]
    titles = [
        re.sub(r"[\W_]", "", unicodedata.normalize("NFKC", p.title).casefold())[:256]
        for p in visible
    ]
    for i, paper in enumerate(visible):
        for j in range(i):
            if not paper.year or paper.year != visible[j].year or not titles[i]:
                continue
            similarity = SequenceMatcher(None, titles[i], titles[j])
            if similarity.quick_ratio() >= 0.92 and similarity.ratio() >= 0.92:
                paper.possible_duplicate = visible[j].possible_duplicate = True
    return visible


async def fetch(session, search: Search, source: Source, timeout: float):
    start, end = search.year_range or [None, None]
    args = {"query": search.query, "limit": search.limit}
    if start:
        args["year_from"] = start
    if end:
        args["year_to"] = end
    message = ""
    if search.language != "all":
        if source == "openalex":
            args["language"] = search.language
        else:
            # 语种后过滤会缩小候选集，多取一些，避免 limit=1 时首条不符就误报无结果。
            args["limit"] = min(100, max(10, search.limit * 2))
            message = "根据标题和摘要推测语种后过滤，可能遗漏部分结果"

    def outcome(status, detail, papers):
        return {
            "source": source,
            "status": status,
            "message": detail,
            "count": len(papers),
        }, papers

    try:
        async with asyncio.timeout(timeout):
            reply = await session.call_tool(TOOLS[source], arguments=args)
        payload = reply.structuredContent
        if reply.isError or not payload:
            return outcome("failed", "检索工具调用失败", [])
        error = payload.get("error")
        if error == "SOURCE_TIMEOUT":
            raise TimeoutError
        if error:
            return outcome("failed", FAILURES.get(error, "来源暂时不可用"), [])

        papers = []
        for value in payload["items"]:
            item = Paper.model_validate(value)
            if item.source != source:
                raise ValueError("来源不符")
            if start and (not item.year or item.year < start):
                continue
            if end and (not item.year or item.year > end):
                continue
            if search.language != "all" and search.language != item.language:
                continue
            papers.append(item)
            if len(papers) >= search.limit:
                break
        return outcome("ok", message, papers)
    except TimeoutError:
        return outcome("timeout", "来源响应超时，请稍后重试", [])
    except (*MCP_ERRORS, ValueError, TypeError, KeyError, AttributeError):
        # MCP 异常可能含查询内容或来源凭据，不向调用方透传。
        return outcome("failed", "检索工具不可用或返回格式异常", [])


async def collect(session, search: Search, timeout: float = 12):
    batches = await asyncio.gather(
        *(fetch(session, search, s, timeout) for s in search.sources)
    )
    return {
        "request_id": search.request_id,
        "items": merge([papers for _, papers in batches], search.limit),
        "statuses": [status for status, _ in batches],
    }
