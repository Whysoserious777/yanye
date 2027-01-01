"""预览初检，选题核实按子问题补检。模型调用前后按命中键复核原文。"""

import re

from sqlalchemy import select

from app.core.exceptions import fail
from app.modules.knowledge import embedding, store
from app.modules.knowledge import repository as repo
from app.modules.paper.model import CurrentVersion

from . import chapter_strategy, lexical, parent_sources


def diversify(hits, runs, breadth=None):
    """优先保留不同论文的最高排名命中，再按融合排名补足。"""
    first, rest, seen = [], [], set()
    for key in dict.fromkeys(hits):
        version = runs[key.partition(":")[0]]
        (rest if version in seen else first).append(key)
        seen.add(version)
    if breadth:
        return (first + rest)[:breadth]
    return (first[:4] + rest + first[4:])[:12]


def rerank(db, owner, keys, query, limit=24, category=None):
    """综合融合排名、查询词覆盖与实验段线索，降低参考文献列表的优先级。"""
    candidates = list(dict.fromkeys(keys))[:limit]
    if len(candidates) < 4:
        return candidates
    rows = repo.resolve(db, owner, candidates, limit=limit)
    if len(rows) != len(candidates):
        return candidates
    terms = set(lexical.tokens(query))

    def score(i):
        text = rows[i]["text"]
        overlap = len(terms.intersection(lexical.tokens(text)))
        measurements = bool(
            re.search(
                r"figure|table |results|measur|latency|wall.clock|overhead|efficiency|accuracy|实验结果|如图|如表|耗时|开销",
                text,
                re.IGNORECASE,
            )
        )
        if category and category != "general":
            measurements = bool(chapter_strategy.signals(category, rows[i]))
        bibliography = (
            len(
                re.findall(
                    r"\[\d+\].{1,60}?(?:19|20)\d{2}|arxiv preprint|in proceedings",
                    text,
                    re.IGNORECASE,
                )
            )
            >= 2
        )
        return (
            1 / (i + 4)
            + 0.36 * overlap / max(1, len(terms))
            + 0.10 * measurements
            - 0.45 * bibliography
        )

    return [candidates[i] for i in sorted(range(len(rows)), key=score, reverse=True)]


def current_versions(db, draft):
    rows = db.execute(
        select(CurrentVersion.paper_id, CurrentVersion.version_id).where(
            CurrentVersion.owner_id == draft.owner_id,
            CurrentVersion.paper_id.in_(draft.papers),
        )
    )
    return dict(rows.all())


def passages(
    db,
    draft,
    query,
    keys,
    current=None,
    *,
    chapter_limit=None,
    only=None,
    category=None,
):
    owner = draft.owner_id
    papers = draft.papers
    if current is None:
        current = current_versions(db, draft)
    versions = {
        v: i + 1
        for i, p in enumerate(papers)
        if (only is None or i + 1 in only) and (v := current.get(p))
    }
    runs = (
        {k: v for k, v in repo.allowed_runs(db, owner).items() if v in versions}
        if versions
        else {}
    )
    # 正文先多取子块，父块合并去重后再按章节限额取用。
    breadth = chapter_limit * 5 if chapter_limit else None
    initial = keys is None
    if initial:
        keys = []
        if runs:
            try:
                vector = embedding.embed([query])[0]
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                OverflowError,
            ):
                vector = None
            try:
                scope = store.scope(owner, list(versions), list(runs))
                keys = [
                    k
                    for k in store.search(
                        scope,
                        vector,
                        query,
                        routes=[],
                        **({"limit": breadth} if breadth else {}),
                    )
                    if k.partition(":")[0] in runs
                ]
                keys = diversify(
                    rerank(db, owner, keys, query, breadth or 24, category),
                    runs,
                    breadth,
                )
            except Exception:  # noqa: BLE001  向量服务异常时回退到已解析原文
                keys = []
        uncovered = set(versions) - {runs[k.partition(":")[0]] for k in keys}
        fallback = lexical.search(db, uncovered, query, limit=breadth or 30)
        if fallback:
            mapping = {**runs, **{k.partition(":")[0]: v for v, k in fallback}}
            keys = diversify(
                keys[:2]
                + [k for _, k in fallback[:2]]
                + keys[2:]
                + [k for _, k in fallback[2:]],
                mapping,
                breadth,
            )
    indexed = [k for k in keys if not k.startswith("raw-")]
    raw = lexical.resolve(db, versions, [k for k in keys if k.startswith("raw-")])
    if any(k.partition(":")[0] not in runs for k in indexed):
        fail(409, "INDEX_CHANGED", "引用来源有变化，请重新预览")
    hits = repo.resolve(db, owner, indexed, limit=breadth or 12) if indexed else []
    if len(hits) != len(indexed):
        fail(409, "INDEX_CHANGED", "原文索引已变化，请重新发送")
    by_key = {**dict(zip(indexed, hits, strict=True)), **raw}
    rows = [by_key[k] for k in keys if k in by_key]
    if len(rows) != len(keys) or any(r["version_id"] not in versions for r in rows):
        fail(409, "INDEX_CHANGED", "引用片段已失效，请重新预览")
    evidence = parent_sources.expand(db, owner, keys, rows, versions, papers)
    if chapter_limit:
        for row, hit in zip(rows, evidence, strict=True):
            hit["_match"] = row["text"]
            if "start_char" in row:
                hit["_range"] = [
                    row["ordinal"],
                    row["start_char"],
                    row["end_char"],
                    row["page_no"],
                ]
    return parent_sources.select_hits(
        keys, evidence, initial=initial, chapter_limit=chapter_limit
    )
