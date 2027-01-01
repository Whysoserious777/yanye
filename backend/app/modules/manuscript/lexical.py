"""向量索引未就绪时，对当前选中且已解析的原文做有界 BM25 检索。"""

import math
import re
from collections import Counter

from sqlalchemy import select

from app.modules.knowledge.chunks import partitions, split
from app.modules.parsing.model import Paragraph, Run

from .parent_sources import restore


def tokens(text):
    for word in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", text.lower()):
        if word.isascii():
            if len(word) > 1 and word not in {
                "the",
                "and",
                "for",
                "of",
                "to",
                "in",
                "on",
                "is",
            }:
                yield word
        else:
            for i in range(len(word) - 1):
                yield word[i : i + 2]


def rows(versions):
    return (
        select(Run.version_id, Paragraph)
        .join(Paragraph, Paragraph.parse_id == Run.id)
        .where(Run.version_id.in_(versions), Run.state == "ready")
    )


def search(db, versions, query, *, limit=30):
    terms = set(tokens(query))
    if not versions or not terms:
        return []
    ranked = []
    df = Counter()
    count = total = 0
    stmt = rows(versions).order_by(Paragraph.ordinal, Run.version_id).limit(5000)
    for version, p in db.execute(stmt.execution_options(yield_per=100)):
        for start, end in split(p.text[:32000]):
            words = Counter(tokens(p.text[start:end]))
            size = words.total()
            count += 1
            total += size
            matches = {term: words[term] for term in terms & words.keys()}
            if matches:
                df.update(matches.keys())
                ranked.append(
                    (
                        version,
                        f"raw-{p.parse_id}:{p.ordinal}:{start}:{end}",
                        matches,
                        size,
                    )
                )
        if count >= 6000:
            break

    def score(item):
        norm = 1.2 * (0.25 + 0.75 * item[3] * count / max(total, 1))
        return sum(
            math.log((count + 1) / (df[w] + 0.5)) * n / (n + norm)
            for w, n in item[2].items()
        )

    return [(v, k) for v, k, _, _ in sorted(ranked, key=score, reverse=True)[:limit]]


def resolve(db, versions, keys):
    """仅从当前文稿已授权版本还原真实切片，拒绝任意位置和过期版本。"""
    found = {}
    wanted = set(keys)
    if not wanted or not versions:
        return found
    ordinals = [
        int(k.split(":")[1])
        for k in wanted
        if re.fullmatch(r"raw-[\w-]{1,40}:\d{1,9}:\d{1,5}:\d{1,5}", k)
    ]
    for v, p in db.execute(rows(versions).where(Paragraph.ordinal.in_(ordinals))):
        groups = []
        for start, end, required, _ in partitions(list(split(p.text[:32000]))):
            if not groups or start + required - groups[-1][0][1] > 2000:
                groups.append([])
            groups[-1].append((p, start, end))
        for group in groups:
            for _, start, end in group:
                key = f"raw-{p.parse_id}:{p.ordinal}:{start}:{end}"
                if key not in wanted:
                    continue
                found[key] = {
                    "context": restore(group),
                    "version_id": v,
                    "page_no": p.page_no,
                    "ordinal": p.ordinal,
                    "start_char": start,
                    "end_char": end,
                    "text": p.text[start:end],
                }
    return found
