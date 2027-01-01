"""选文范围内的文献地图。题录和摘要只用于导航，不作为原文证据。"""

import json
import math
import re
from collections import Counter, defaultdict
from functools import lru_cache

from sqlalchemy import select

from app.core.exceptions import fail
from app.infrastructure.database.repository import owned
from app.modules.paper.model import Paper
from app.modules.project.model import Project
from app.modules.reading.prompts import estimate

from . import repository

GUIDE = "literature_map 是题名和摘要的关键词分组，仅供导航，不作证据。论文可跨组，paper 为原始引用编号，未列出不表示不存在。"
STOP = {
    "this",
    "that",
    "with",
    "from",
    "based",
    "using",
    "study",
    "research",
    "paper",
    "method",
    "methods",
    "results",
    "analysis",
    "proposed",
    "propose",
    "approach",
    "new",
    "model",
    "models",
    "data",
    "learning",
    "for",
    "the",
    "and",
    "are",
    "have",
    "has",
    "our",
    "their",
    "these",
    "can",
    "which",
    "through",
    "into",
    "than",
    "also",
    "more",
    "show",
    "was",
    "were",
    "used",
    "how",
    "its",
    "not",
    "but",
    "such",
    "two",
    "use",
    "performance",
    "system",
    "problem",
    "研究",
    "方法",
    "分析",
    "基于",
    "一种",
    "本文",
    "提出",
    "模型",
    "数据",
    "结果",
    "实验",
    "技术",
    "应用",
    "进行",
    "算法",
    "通过",
    "我们",
    "可以",
}
METHODS = {
    "实验": r"实验|实验性|\bexperiment(?:s|al)?\b",
    "仿真": r"仿真|模拟实验|\bsimulations?\b",
    "综述": r"综述|文献回顾|\bsurvey\b|\bliterature review\b",
    "消融": r"消融|\bablation\b",
    "案例研究": r"案例研究|\bcase stud(?:y|ies)\b",
    "元分析": r"元分析|荟萃分析|\bmeta.analysis\b",
}


def for_project(db, user, project_id, ids):
    project = owned(db, user, Project, project_id)
    return build(load(db, project, ids))


def load(db, project, ids):
    ids = [str(k) for k in ids]
    if len(set(ids)) != len(ids) or set(ids) != repository.linked(db, project, ids):
        fail(422, "STALE_PAPERS", "请核对当前课题的选文")
    rows = db.execute(
        select(Paper.id, Paper.title, Paper.year, Paper.abstract).where(
            Paper.owner_id == project.owner_id, Paper.id.in_(ids)
        )
    )
    found = {
        k: {"title": title, "year": year, "abstract": (abstract or "")[:1500]}
        for k, title, year, abstract in rows
    }
    if len(found) != len(ids):
        fail(422, "STALE_PAPERS", "选文已变化，请刷新")
    return [found[k] for k in ids]


def terms(text):
    for segment in re.findall(
        r"[a-z][a-z0-9-]{1,39}(?: +[a-z][a-z0-9-]{1,39})*|[\u4e00-\u9fff]+",
        text.casefold(),
    ):
        if segment.isascii():
            words = segment.split()
            for i, w in enumerate(words):
                if w not in STOP:
                    yield w
                if (
                    i
                    and (w not in STOP or w in {"learning", "data", "model", "models"})
                    and words[i - 1] not in STOP
                ):
                    yield words[i - 1] + " " + w
        else:
            for word in re.split(
                r"基于|一种|研究|方法|本文|提出|的|与|和|在|了|对|及|中|将|为", segment
            ):
                for n in (2, 3, 4):
                    for i in range(len(word) - n + 1):
                        if word[i : i + n] not in STOP:
                            yield word[i : i + n]


@lru_cache(maxsize=1024)
def profile(title, abstract):
    """内容变化时只重新提取变化论文的特征，分组始终按本次选文重算。"""
    counts = Counter(terms(abstract))
    weights = {t: min(n, 3) for t, n in counts.items()}
    for t in terms(title):
        weights[t] = weights.get(t, 0) + 6
    methods = tuple(
        k
        for k, v in METHODS.items()
        if re.search(v, title + " " + abstract, re.IGNORECASE)
    )
    return dict(Counter(weights).most_common(120)), methods


def years(papers, ids):
    values = [papers[n - 1].get("year") for n in ids if papers[n - 1].get("year")]
    return [min(values), max(values)] if values else []


def build(papers):
    profiles = [profile(p["title"], p.get("abstract", "")) for p in papers]
    index = defaultdict(set)
    for i, (weights, _) in enumerate(profiles, 1):
        for t in weights:
            index[t].add(i)
    n = len(papers)

    def score(term):
        ids = index[term]
        bonus = 1.6 if " " in term else (len(term) / 2 if not term.isascii() else 1)
        return (
            bonus
            * math.log(1 + n / len(ids))
            * sum(profiles[i - 1][0][term] for i in ids)
        )

    ranked = sorted(
        (
            t
            for t, ids in index.items()
            if len(ids) >= 2 and (n <= 4 or len(ids) <= n * 0.85)
        ),
        key=score,
        reverse=True,
    )
    if not ranked:
        ranked = sorted(
            (t for t, ids in index.items() if len(ids) >= 2), key=score, reverse=True
        )
    groups = []
    covered = Counter()
    for term in ranked:
        ids = index[term]
        if not any(covered[i] < 2 for i in ids):
            continue
        if any(len(ids & prior) >= 0.75 * len(ids | prior) for _, prior in groups):
            continue
        groups.append((term, ids))
        covered.update(ids)
        if len(groups) >= 16:
            break
    other = set(range(1, n + 1)) - covered.keys()
    if other:
        groups.append(("其他选文", other))
    topics = []
    for term, ids in groups:
        ordered = sorted(
            ids,
            key=lambda i: (
                -profiles[i - 1][0].get(term, 0),
                -(papers[i - 1].get("year") or 0),
                i,
            ),
        )
        methods = Counter(k for i in ordered for k in profiles[i - 1][1])
        topics.append(
            {
                "id": f"T{len(topics) + 1}",
                "label": term,
                "papers": ordered,
                "years": years(papers, ordered),
                "methods": dict(methods.most_common()),
            }
        )
    return {
        "count": n,
        "years": years(papers, range(1, n + 1)),
        "missing": sum(not p.get("abstract") for p in papers),
        "topics": topics,
    }


def overview(tree):
    result = dict(tree, topics=[])
    for t in tree["topics"]:
        item = dict(
            t,
            count=len(t["papers"]),
            papers=t["papers"][:5],
            methods=list(t["methods"])[:3],
        )
        result["topics"].append(item)
    if estimate(json.dumps(result, ensure_ascii=False)) > 3000:
        result["topics"] = [
            dict(t, papers=t["papers"][:2], methods=[]) for t in result["topics"]
        ]
    if estimate(json.dumps(result, ensure_ascii=False)) > 3000:
        result["topics"] = [
            {"id": t["id"], "label": t["label"][:32], "count": t["count"]}
            for t in result["topics"]
        ]
    return result


def expand_topic(tree, topic):
    return next((t["papers"] for t in tree["topics"] if t["id"] == topic), [])


def requested_topics(query):
    return set(re.findall(r"(?<![A-Z0-9])T\d{1,2}(?![A-Z0-9])", query.upper()))


def navigate(context, query, preferred=()):
    """把题录按问题和主题排序，保留原始论文编号，并控制发送到模型的内容。"""
    papers = context["papers"]
    if not papers:
        return context
    tree = build(papers)
    focus = set(terms(query))
    requested = requested_topics(query)
    preferred = set(preferred)
    for topic in requested:
        preferred.update(expand_topic(tree, topic))

    def score(i):
        p = papers[i - 1]
        weights, _ = profile(p["title"], p.get("abstract", ""))
        return (
            i in preferred,
            sum(weights[k] for k in sorted(focus & weights.keys())),
            -i,
        )

    order = sorted(range(1, len(papers) + 1), key=score, reverse=True)
    if len(papers) > 16:
        samples = [t["papers"][0] for t in tree["topics"]]
        order = list(
            dict.fromkeys(
                [i for i in order if i in preferred][:12] + order[:8] + samples + order
            )
        )
    selected = []
    remaining = 8500
    for i in order[:24]:
        p = papers[i - 1]
        item = dict(
            p,
            paper=i,
            abstract=p.get("abstract", "")[: 1500 if len(papers) <= 6 else 360],
        )
        cost = estimate(json.dumps(item, ensure_ascii=False))
        if cost <= remaining:
            selected.append(item)
            remaining -= cost
    return dict(
        context,
        papers=sorted(selected, key=lambda x: x["paper"]),
        literature_map=overview(tree),
    )
