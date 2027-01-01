"""在选中的论文版本内展开命中子块，保留原文定位及题录。"""

import hashlib
import json
from collections import defaultdict

from sqlalchemy import select, tuple_

from app.core.exceptions import fail
from app.modules.knowledge import repository as repo
from app.modules.knowledge.model import Chunk
from app.modules.paper.model import CurrentVersion, Paper
from app.modules.reading.prompts import estimate


def restore(parts):
    """合并同一段落内重叠的区间，跨段保留换行。"""
    spans = []
    pages = []
    for row, start, end in parts:
        if row.page_no and row.page_no not in pages:
            pages.append(row.page_no)
        if spans and spans[-1][0].ordinal == row.ordinal and start <= spans[-1][2]:
            spans[-1] = (row, spans[-1][1], max(end, spans[-1][2]))
        else:
            spans.append((row, start, end))
    return {
        "text": "\n".join(row.text[a:b] for row, a, b in spans),
        "pages": pages,
        "section": parts[0][0].section_path,
        "ranges": [[row.ordinal, a, b, row.page_no] for row, a, b in spans],
    }


def expand(db, owner, keys, rows, versions, papers):
    if not keys:
        return []
    metadata = {
        version: paper
        for version, paper in db.execute(
            select(CurrentVersion.version_id, Paper)
            .join(Paper, Paper.id == CurrentVersion.paper_id)
            .where(
                CurrentVersion.owner_id == owner,
                Paper.owner_id == owner,
                CurrentVersion.version_id.in_(versions),
                Paper.id.in_(papers),
            )
        )
    }
    wanted = {
        (key.partition(":")[0], r["parent"])
        for key, r in zip(keys, rows, strict=True)
        if "parent" in r
    }
    groups = defaultdict(list)
    if wanted:
        stmt = (
            repo.fragments()
            .where(
                tuple_(Chunk.run_id, Chunk.parent).in_(wanted),
                Chunk.run_id.in_(select(repo.scope(owner).subquery().c.id)),
            )
            .order_by(Chunk.seq)
        )
        for c, p in db.execute(stmt):
            groups[c.run_id, c.parent].append((p, c.start_char, c.end_char))
    enriched = []
    for key, r in zip(keys, rows, strict=True):
        version = r["version_id"]
        paper = metadata.get(version)
        if not paper or papers[versions[version] - 1] != paper.id:
            fail(409, "INDEX_CHANGED", "论文版本已变化，请重新检索")
        run = key.partition(":")[0]
        if "parent" in r:
            parts = groups[run, r["parent"]]
            if not parts:
                fail(409, "INDEX_CHANGED", "父块已失效，请重新检索")
            source = restore(parts)
            identity = f"{run}:{r['parent']}"
        else:
            source = r.get(
                "context",
                {
                    "text": r["text"],
                    "pages": [r["page_no"]] if r["page_no"] else [],
                    "section": r.get("section_path"),
                },
            )
            identity = run + str(source.get("ranges", key))
        enriched.append(
            {
                **source,
                "paper": versions[version],
                "version_id": version,
                "page": r["page_no"],
                "paragraph": r["ordinal"],
                "parent_id": hashlib.sha256(identity.encode()).hexdigest()[:20],
                "title": paper.title,
                "year": paper.year,
                "authors": paper.authors[:500]
                + ("…" if len(paper.authors) > 500 else ""),
                "doi": paper.doi,
            }
        )
    return enriched


def cost(row):
    return estimate(json.dumps(row, ensure_ascii=False))


def select_hits(keys, rows, *, initial, chapter_limit=None):
    """聊天沿用原预算，正文在章节组装时统一分配预算。"""
    seen = set()
    selected = []
    evidence = []
    remaining = 4000
    for key, row in zip(keys, rows, strict=True):
        if row["parent_id"] in seen:
            continue
        if chapter_limit and len(evidence) >= chapter_limit:
            break
        size = cost(row)
        if (
            not chapter_limit
            and initial
            and evidence
            and (size > remaining or len(evidence) >= 5)
        ):
            continue
        seen.add(row["parent_id"])
        remaining -= size
        selected.append(key)
        evidence.append(row)
    return selected, evidence
