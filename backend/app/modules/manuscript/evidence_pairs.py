"""把章节核查提出的可比性疑点绑定到原文。"""

GUIDE = (
    '同一 JSON 增加 "pairs":[{"unit":1,"left":2,"right":3,"kind":"conditions"}]。'
    "unit 为 topics 从1起的序号，left 和 right 为不同论文的 evidence.ref，不能填论文号。"
    "仅针对同一问题且节选有明确差异时提出，最多两组，每单元一组，无则空数组。"
    "kind 选 conditions（样本、基线、指标口径不同）、time（版本或研究时期变化）、"
    "disagreement（可比条件下结论相反）、uncertain（表面分歧但条件不全）。"
    "仅发表年份不同不构成差异。条件缺失时优先在 requests 中用 metric 定向补查，conditions 只用于 pairs。"
)

KINDS = {"conditions", "time", "disagreement", "uncertain"}


def validate(raw, hits, count):
    result = []
    used = set()
    for item in raw[:8] if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        unit, left, right, kind = (
            item.get(k) for k in ("unit", "left", "right", "kind")
        )
        if not all(type(n) is int for n in (unit, left, right)):
            continue
        if not (
            1 <= unit <= count and 1 <= left <= len(hits) and 1 <= right <= len(hits)
        ):
            continue
        if not isinstance(kind, str) or kind not in KINDS or unit in used:
            continue
        if hits[left - 1]["paper"] == hits[right - 1]["paper"]:
            continue
        refs = sorted([left, right])
        if any(p["refs"] == refs for p in result):
            continue
        result.append({"unit": unit, "refs": refs, "kind": kind})
        used.add(unit)
        if len(result) == 2:
            break
    return result


def prioritize(pool, chosen, pairs, number, cap):
    """成对预留席位，剩余席位保持原来的相关性排序。"""
    pair = next((p for p in pairs if p["unit"] == number), None)
    if not pair:
        return chosen, None
    rows = [h for h in pool if h.get("_ref") in pair["refs"]]
    if len(rows) != 2 or cap < 2:
        return chosen, None
    rest = [h for h in chosen if h.get("_ref") not in pair["refs"]]
    return (rows + rest)[:cap], {
        "kind": pair["kind"],
        "papers": [h["paper"] for h in rows],
    }
