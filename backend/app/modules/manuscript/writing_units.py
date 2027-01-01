"""根据篇幅拆分章节，按单元主题和已用来源选择证据。"""

import math
import re
from collections import Counter

from . import chapter_strategy as strategy
from .lexical import tokens

REVIEW = re.compile(
    r"现状|综述|相关工作|相关研究|文献调研|文献评述|研究概况|国内外研究|研究进展|文献回顾|研究动态|\b(related (work|studies|research)|review|survey|prior work|state[ -]of[ -]the[ -]art|research progress)\b",
    re.IGNORECASE,
)
INTRO = re.compile(
    r"绪论|引言|背景|前言|\b(introduction|background|overview)\b", re.IGNORECASE
)
END = re.compile(
    r"讨论|结论|展望|总结|局限性|\b(discussion|conclusions?|outlook|limitations|future work)\b",
    re.IGNORECASE,
)
EXPERIMENT = re.compile(
    r"实验|评估|评测|结果|消融|性能分析|\b(experiments?|experimental|results?|evaluation|ablation|performance analysis)\b",
    re.IGNORECASE,
)
METHOD = re.compile(
    r"方法|模型|设计|算法|架构|实现|方案|\b(methods?|methodology|models?|design|algorithms?|architecture|implementation|approach(?:es)?)\b",
    re.IGNORECASE,
)


def role(title):
    """标题优先级统一用于预算、检索和行文，避免实验结果与讨论被当作结论。"""
    for pattern, name in (
        (REVIEW, "review"),
        (INTRO, "intro"),
        (EXPERIMENT, "experiment"),
        (END, "discussion"),
        (METHOD, "method"),
    ):
        if pattern.search(title):
            return name
    return "general"


LENGTH = re.compile(
    r"(?<![\d.])(\d{1,3}(?:,\d{3})+|\d{2,6})\s*(?:个?字(?!母)|词|words?\b)",
    re.IGNORECASE,
)


def policy(title, papers):
    """返回候选池上限、单元证据上限和无篇幅要求时的默认单元数。"""
    category = role(title)
    if category == "review":
        return (40 if papers <= 30 else 50, 15, 3)
    if category == "intro":
        return (30 if papers <= 15 else 40 if papers <= 30 else 50, 12, 2)
    if category == "discussion":
        return (10 if papers <= 10 else 15, 6, 1)
    if category == "experiment":
        return (10 if papers <= 10 else 20, 8, 1)
    return (15 if papers <= 10 else 20, 8, 1)


def target(context, index, *, local_only=False):
    if context.get("targets") and context["targets"][index]:
        return context["targets"][index]
    chapter = context["chapters"][index]
    title = re.sub(
        r"^(?:第[一二三四五六七八九十百\d]+章|\d+[.、 ]*)\s*", "", chapter["title"]
    )
    rules = context.get("requirements", "")

    def number(s):
        match = LENGTH.search(s)
        return int(match[1].replace(",", "")) if match else 0

    local = number(chapter["title"]) or number(chapter["focus"])
    if local:
        return local
    for pattern in (
        re.escape(title) if title else r"(?!)",
        r"每(?:一)?章|各章|each chapter|per chapter",
    ):
        for part in re.split(r"[，。；;\n]|,(?!\d)", rules):
            m = re.search(pattern, part, re.IGNORECASE)
            if m and (n := number(part[m.end() :]) or number(part[: m.start()])):
                return n
    if local_only:
        return 0
    total = re.search(
        r"(?:全文|全篇|总字数|总计|in total|total length)[^\d]{0,15}("
        + LENGTH.pattern
        + ")",
        rules,
        re.IGNORECASE,
    )
    whole = number(total[1]) if total else 0
    if not whole:
        suffix = re.search(
            LENGTH.pattern + r"\s*(?:in total|overall|总计)", rules, re.IGNORECASE
        )
        whole = number(suffix[0]) if suffix else 0
    if whole:
        fixed = [
            target(context, i, local_only=True) for i in range(len(context["chapters"]))
        ]
        available = whole - sum(fixed)
        if available <= 0:
            return 0
        share, remainder = divmod(available, fixed.count(0))
        return share + int(fixed[:index].count(0) < remainder)
    return 0


def schedule(context, index):
    chapter = context["chapters"][index]
    pool, cap, default = policy(chapter["title"], len(context["papers"]))
    size = target(context, index)
    step = 350 if context.get("language") == "en" else 600
    count = min(12, max(1, math.floor(size / step + 0.5))) if size else default
    if size:
        minimum = {15: 10, 12: 8, 8: 5, 6: 3}[cap]
        cap = max(minimum, min(cap, math.ceil(cap * size / (step * count))))
    return {"pool": pool, "cap": cap, "count": count, "size": size}


def topics(chapter, goal, count):
    proposed = goal.get("topics", [])
    if (
        len(proposed) == count
        and all(t.strip() and len(t) <= 180 for t in proposed)
        and len(set(proposed)) == count
    ):
        return proposed
    lines = [
        s.strip() for s in re.split(r"[，,；;。\n、]+", chapter["focus"]) if s.strip()
    ]
    if len(lines) >= count:
        return [
            "；".join(lines[i * len(lines) // count : (i + 1) * len(lines) // count])
            for i in range(count)
        ]
    return [
        f"{chapter['focus']}（按要点顺序展开第{i + 1}/{count}部分）"
        for i in range(count)
    ]


def identity(hit):
    return hit["paper"], hit.get("parent_id", hit["text"])


def missing(hits, topic, initial):
    terms = set(tokens(topic)) - set(tokens(initial))
    return bool(terms) and not any(terms.intersection(tokens(h["text"])) for h in hits)


def choose(hits, topic, cap, done, added, *, category="general"):
    """相关性优先，同等相关时优先新来源，避免连续使用同一批原文。"""
    used = Counter(p for part in done for p in part["papers"])
    cited = Counter(p for part in done for p in part["cited"])
    seen = {identity(h) for part in done for h in part["hits"]}
    terms = set(tokens(topic))
    wide = category in {"intro", "review"}
    detailed = category in {"method", "experiment"}
    clues = [strategy.signals(category, h) for h in hits]
    scored = []
    for i, h in enumerate(hits):
        words = set(
            tokens(" ".join([h.get("title") or "", h.get("section") or "", h["text"]]))
        )
        match = len(terms & words) / max(1, len(terms))
        novelty = 0.18 if not used[h["paper"]] else -0.05 * min(cited[h["paper"]], 3)
        score = match + novelty + 0.12 / (1 + i / 8) - 0.32 * (identity(h) in seen)
        if wide and not used[h["paper"]]:
            score += 0.14
        if clues[i]:
            score += 0.18 if detailed or category == "discussion" else 0.06
        if i >= len(hits) - added:
            score += 0.15
        scored.append((score, i))
    order = sorted(scored, key=lambda x: -x[0])
    selected = []
    counts = Counter()
    covered = {}

    def priority(item):
        score, i = item
        paper = hits[i]["paper"]
        penalty = 0.55 if wide else 0.25
        # 同篇定义与过程、实验设置与结果可以相互补足，第三块起恢复重复惩罚。
        if (
            detailed
            and counts[paper] == 1
            and covered[paper]
            and clues[i] - covered[paper]
        ):
            score += 0.32
        return score - penalty * counts[paper]

    while order and len(selected) < cap:
        best = max(order, key=priority)
        order.remove(best)
        hit = hits[best[1]]
        selected.append(hit)
        counts[hit["paper"]] += 1
        covered.setdefault(hit["paper"], set()).update(clues[best[1]])
    return selected


def unit_context(schedule, names, done, language):
    i = len(done)
    count = len(names)
    size = schedule["size"]
    return {
        "number": i + 1,
        "total": count,
        "topic": names[i],
        "topics": names,
        "target": size // count + int(i < size % count) if size else None,
        "measure": "words" if language == "en" else "字",
        "completed": [part["summary"][:180] or part["text"][:180] for part in done],
        "previous_end": done[-1]["text"][-900:] if done else "",
        "cited": sorted({p for part in done for p in part["cited"]}),
    }


def record(result, kept, topic):
    papers = sorted({h["paper"] for h in kept})
    cited = {int(n) for n in re.findall(r"\[(\d{1,4})\]", result["text"])}
    return {
        "topic": topic,
        "text": result["text"],
        "summary": result.get("summary", ""),
        "hits": kept,
        "papers": papers,
        "cited": sorted(cited.intersection(papers)),
    }


def merge(done):
    text = "\n\n".join(part["text"] for part in done)
    summaries = [p["summary"] for p in done if p["summary"]]
    summary = " ".join(s[: 970 // len(summaries)] for s in summaries)
    return {"text": text, "summary": summary}
