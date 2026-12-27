import json
import re
from urllib.parse import urlsplit

from defusedxml import ElementTree
from pydantic import BaseModel


class Paper(BaseModel):
    source: str
    source_id: str
    title: str
    authors: list[str]
    year: int | None
    doi: str | None
    abstract: str
    landing_url: str
    open_pdf_url: str | None
    language: str | None
    citation_count: int | None = None
    links: list[str]


class Result(BaseModel):
    items: list[Paper]
    error: str | None = None


def safe_link(value):
    if not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme in {"https", "http"}
            and url.hostname
            and url.username is None
            and not re.search(r"[\s\\\x00-\x1f]", value)
        ):
            return value
    except ValueError:
        pass
    return None


def doi(value):
    normalized = re.sub(
        r"^(?:https?://(?:dx\.)?doi\.org/|doi:)\s*", "", (value or "").lower().strip()
    )
    return (
        normalized if normalized.startswith("10.") and len(normalized) <= 300 else None
    )


def abstract(index):
    # 按位置排序，不根据外部提供的最大位置分配数组。
    words = {}
    for word, positions in (index or {}).items():
        for pos in positions:
            if isinstance(pos, int) and 0 <= pos < 16000:
                words[pos] = word
    output = []
    remaining = 16000
    for pos in sorted(words):
        output.append(words[pos][:remaining])
        remaining -= len(words[pos]) + 1
        if remaining <= 0:
            break
    return " ".join(output)


def openalex_params(query, limit, start, end, language, key):
    params = {
        "search": query,
        "per_page": limit,
        "select": "id,title,doi,authorships,publication_year,abstract_inverted_index,"
        "primary_location,best_oa_location,language,cited_by_count",
    }
    filters = []
    if start:
        filters.append(f"from_publication_date:{start:04d}-01-01")
    if end:
        filters.append(f"to_publication_date:{end:04d}-12-31")
    if language:
        filters.append("language:" + language)
    if filters:
        params["filter"] = ",".join(filters)
    if key:
        params["api_key"] = key
    return params


def parse_openalex(data):
    rows = json.loads(data)["results"]
    if not isinstance(rows, list):
        raise TypeError
    items = []
    for row in rows:
        source_id = (row.get("id") or "").rsplit("/", 1)[-1]
        title = (row.get("title") or "").strip()
        if not re.fullmatch(r"W\d+", source_id) or not title:
            continue
        canonical = "https://openalex.org/" + source_id
        primary = row.get("primary_location") or {}
        best = row.get("best_oa_location") or {}
        landing = safe_link(primary.get("landing_page_url")) or canonical
        pdf = safe_link(best.get("pdf_url"))
        if not pdf and primary.get("is_oa"):
            pdf = safe_link(primary.get("pdf_url"))
        links = [canonical, landing, safe_link(best.get("landing_page_url")), pdf]
        authors = [
            (entry.get("author") or {}).get("display_name")
            for entry in row.get("authorships") or []
        ]
        items.append(
            Paper(
                source="openalex",
                source_id=source_id,
                title=title[:500],
                authors=[a for a in authors if a],
                year=row.get("publication_year"),
                doi=doi(row.get("doi")),
                abstract=abstract(row.get("abstract_inverted_index")),
                landing_url=landing,
                open_pdf_url=pdf,
                language=row.get("language"),
                citation_count=row.get("cited_by_count"),
                links=list(dict.fromkeys(filter(None, links))),
            )
        )
    if rows and not items:
        raise ValueError
    return items


def arxiv_params(query, limit, start, end):
    terms = re.findall(r'"([^"]+)"|([^\s"]+)', query.replace("\\", " "))
    parts = []
    for phrase, token in terms:
        if token.upper() in {"AND", "OR", "ANDNOT"}:
            if parts and parts[-1].startswith("all:"):
                parts.append(token.upper())
            continue
        if parts and parts[-1].startswith("all:"):
            parts.append("AND")
        parts.append(f'all:"{phrase or token}"')
    if not parts or not parts[-1].startswith("all:"):
        raise ValueError
    expression = " ".join(parts)
    if start or end:
        expression = f"({expression}) AND submittedDate:[{start or 1991:04d}01010000 TO {end or 9999:04d}12312359]"
    return {"search_query": expression, "max_results": limit, "sortBy": "relevance"}


ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"


def parse_arxiv(data):
    root = ElementTree.fromstring(data, forbid_dtd=True)
    if root.tag != ATOM + "feed":
        raise ValueError
    items = []
    entries = root.findall(ATOM + "entry")
    for entry in entries:
        raw_id = entry.findtext(ATOM + "id") or ""
        if "/api/errors" in raw_id:
            raise ValueError
        match = re.fullmatch(
            r"https?://arxiv\.org/abs/((?:\d{4}\.\d{4,5}|[a-zA-Z.-]+/\d{7}))(v\d+)?",
            raw_id,
        )
        title = " ".join((entry.findtext(ATOM + "title") or "").split())
        if not match or not title:
            continue
        # 多个版本按同一来源标识去重，链接仍定位到本次检索的版本。
        source_id, version = match.groups()
        versioned = source_id + (version or "")
        landing = "https://arxiv.org/abs/" + versioned
        pdf = "https://arxiv.org/pdf/" + versioned
        year = (entry.findtext(ATOM + "published") or "")[:4]
        summary = " ".join((entry.findtext(ATOM + "summary") or "").split())[:16000]
        authors = [a.findtext(ATOM + "name") for a in entry.findall(ATOM + "author")]
        text = title + summary
        chinese = len(re.findall(r"[\u4e00-\u9fff]", text)) > len(text) * 0.2
        items.append(
            Paper(
                source="arxiv",
                source_id=source_id,
                title=title[:500],
                authors=[a for a in authors if a],
                year=int(year) if year.isdigit() else None,
                doi=doi(entry.findtext(ARXIV + "doi")),
                abstract=summary,
                landing_url=landing,
                open_pdf_url=pdf,
                language="zh" if chinese else "en",
                links=[landing, pdf],
            )
        )
    if entries and not items:
        raise ValueError
    return items
