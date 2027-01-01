"""正文篇幅分配、计数与有限次数的局部修订。"""

import math
import re

from app.core.exceptions import fail

from . import prose

RETRIES = 2
MARK = re.compile(
    r"\[\s*\d+(?:\s*[,，\-–]\s*\d+)*\s*\]|【待补[^】]*】|\[(?:Evidence needed|Pending data)[^\]]*\]",
    re.IGNORECASE,
)
WORD = re.compile(r"[A-Za-zÀ-ÖØ-öø-ÿ0-9]+(?:[’'‐‑-][A-Za-zÀ-ÖØ-öø-ÿ0-9]+)*")
HAN = re.compile(r"[\u3400-\u9fff\U00020000-\U000323af]")


def localize(result, language):
    """保留待补含义，统一正文与摘要中的占位符语言。"""
    markers = (("【待补证据】", "[Evidence needed]"), ("【待补充】", "[Pending data]"))
    data = dict(result)
    for field in ("text", "summary"):
        if not data.get(field):
            continue
        for zh, en in markers:
            if language == "en":
                data[field] = re.sub(
                    r"(?<=\S)" + re.escape(zh), " " + en, data[field]
                ).replace(zh, en)
            else:
                data[field] = data[field].replace(en, zh)
    return data


def count(text, language):
    text = MARK.sub("", text)
    return len(WORD.findall(text)) + (len(HAN.findall(text)) if language == "zh" else 0)


def bounds(target):
    return (target * 85 + 99) // 100, target * 2


def allocate(context, total, chapters):
    n = len(context["chapters"])
    if not total and not chapters:
        return []
    targets = list(chapters or [None] * n)
    if len(targets) != n:
        fail(422, "BAD_LENGTH", "章节数量已变化，请重新填写篇幅")
    fixed = sum(v or 0 for v in targets)
    missing = targets.count(None)
    if total:
        if not missing and fixed != total:
            fail(422, "BAD_LENGTH", "各章目标之和必须等于全文目标")
        if missing:
            base, extra = divmod(total - fixed, missing)
            for i, x in enumerate(targets):
                if x is None:
                    targets[i] = base + int(extra > 0)
                    extra -= 1
    maximum = 4000 if context["language"] == "en" else 7500
    if any(x is not None and not 100 <= x <= maximum for x in targets):
        fail(
            422, "BAD_LENGTH", f"分配后每章应在 100 至 {maximum} 之间，请调整篇幅或拆章"
        )
    return targets if any(targets) else []


def write_unit(data, write, done, size, language, *, previous=None):
    unit = data["unit"]
    used = sum(count(p["text"], language) for p in done)
    left = unit["total"] - len(done)
    step = size / unit["total"]
    target = round(max(step * 0.65, min(step * 1.35, (size - used) / left)))
    # 约束累计偏差，给后续单元保留空间，最后一个单元直接按整章验收。
    low, high = bounds(round(step * unit["number"]))
    # 早期单元允许借用后面的篇幅，最后一段收回余量。
    slack = round(min(0.4, 0.18 * (left - 1)) * step)
    low -= slack
    high = min(high + slack, size * 2 - math.ceil(step * (left - 1)))
    low = max(1 if left == 1 else math.ceil(0.60 * step), low - used)
    high = high - used if left == 1 else min(math.floor(2 * step), high - used)
    unit.update(target=max(low, min(high, target)), minimum=low, maximum=high)
    allowed = {h["paper"] for h in data.get("evidence", [])}
    unit["allowed_citations"] = sorted(allowed)
    for attempt in range(RETRIES + 1):
        result = localize(write(data), language)
        actual = count(result["text"], language)
        unsupported = {
            int(n) for n in re.findall(r"\[(\d{1,4})\]", result["text"])
        } - allowed
        problems = prose.issues(result["text"], data, done, previous=previous)
        if low <= actual <= high and not unsupported and not problems:
            return result
        if attempt < RETRIES:
            data = {
                **data,
                "revision": {
                    "actual": actual,
                    "problems": problems,
                    "unsupported": sorted(unsupported),
                    "change": "保持篇幅，修正所列问题及无依据的论断"
                    if low <= actual <= high
                    else f"必须缩短约{actual - unit['target']}，合并次要论点"
                    if actual > high
                    else f"必须增加约{unit['target'] - actual}，展开论证",
                    "previous": result["text"][:6000],
                    "instruction": "仅重写本单元至 target 附近。按实际计数比例调整，过长删减复述，过短补充原文条件、比较依据与局限。保留有效引文和数字，不得凑字。",
                },
            }
    if problems:
        fail(422, "PROSE_MISMATCH", problems[0])
    if unsupported:
        fail(422, "CITATION_MISMATCH", "修订后仍引用本单元未提供的文献，请重试")
    fail(422, "LENGTH_MISMATCH", "本单元两次修订后篇幅仍不合格，请重试")
