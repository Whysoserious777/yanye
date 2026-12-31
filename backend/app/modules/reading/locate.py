"""在已解析段落中定位原文选段，保留段落、页码与字符区间。"""

import re


def normalize(text):
    return re.sub(r"\s+", " ", text).strip()


def _mapped(text):
    """压缩空白并保留每个归一化字符对应的原文字符下标。"""
    chars = []
    indexes = []
    space = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if chars and not space:
                chars.append(" ")
                indexes.append(i)
                space = True
        else:
            chars.append(ch)
            indexes.append(i)
            space = False
    while chars and chars[-1] == " ":
        chars.pop()
        indexes.pop()
    return "".join(chars), indexes


def locate(selection, rows, page_no=None):
    """返回 [(段落, start, end, quote)]；选段跨段时按段拆分，找不到时返回空列表。"""
    needle = normalize(selection)
    if not needle:
        return []
    pieces = []
    spans = []
    offset = 0
    for row in rows:
        norm, indexes = _mapped(row.text)
        if not norm:
            continue
        if pieces:
            pieces.append(" ")
            offset += 1
        spans.append((row, offset, len(norm), indexes))
        pieces.append(norm)
        offset += len(norm)
    combined = "".join(pieces)
    # 只限制匹配起点，选段末尾仍可跨段、跨页。
    at = -1
    if page_no is not None:
        for row, start, length, _ in spans:
            if row.page_no != page_no:
                continue
            at = combined.find(needle, start, start + length + len(needle) - 1)
            if at >= 0:
                break
    if at < 0:
        at = combined.find(needle)
    if at < 0:
        return []
    end = at + len(needle)
    found = []
    for row, start, length, indexes in spans:
        stop = start + length
        if stop <= at or start >= end:
            continue
        a = max(at, start) - start
        b = min(end, stop) - start
        s = indexes[a]
        e = indexes[b - 1] + 1
        found.append((row, s, e, row.text[s:e]))
    return found
