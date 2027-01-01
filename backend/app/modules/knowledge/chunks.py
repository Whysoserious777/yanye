import re

from .model import Chunk

LEGACY = "section-2000-480-v1"
STRATEGY = "section-2000-480-v2"
SUPPORTED = (LEGACY, STRATEGY)
BOUNDARY = re.compile(r"[。！？；\n]|[.!?;](?=\s)")


def original_split(text, limit=480):
    start = 0
    while start < len(text):
        end = min(start + limit, len(text))
        if end < len(text):
            ends = [m.end() for m in BOUNDARY.finditer(text, start, end)]
            if ends:
                end = ends[-1]
        if text[start:end].strip():
            yield start, end
        start = end


def split(text, limit=480, strategy=STRATEGY):
    """仅调整短尾和前一块，保留原文坐标。"""
    if strategy == LEGACY:
        yield from original_split(text, limit)
        return
    if strategy != STRATEGY:
        raise ValueError("未知分片版本")
    parts = list(original_split(text, limit))
    if len(parts) >= 2:
        left, mid = parts[-2]
        start, end = parts[-1]
        if mid == start and end - start < limit // 2:
            if end - left <= limit:
                parts[-2:] = [(left, end)]
            else:
                center = (left + end) // 2
                edge = min(32, limit // 10)
                parts[-2:] = [(left, center + edge), (center - edge, end)]
    yield from parts


def partitions(parts):
    """预留重叠尾块空间，返回父块所需空间及与前块重叠量。"""
    for i, (start, end) in enumerate(parts):
        required = end - start
        if i + 1 < len(parts) and parts[i + 1][0] < end:
            required = parts[i + 1][1] - start
        overlap = max(0, parts[i - 1][1] - start) if i else 0
        yield start, end, required, overlap


def chunks(run_id, rows, strategy=STRATEGY):
    # 同一父块的有序子块共同描述父块的精确原文范围。
    parent = size = seq = 0
    section = None
    for row in rows:
        parts = list(split(row.text, strategy=strategy))
        for start, end, required, overlap in partitions(parts):
            if (
                not parent
                or row.section_path != section
                or size + required - overlap > 2000
            ):
                parent += 1
                size = 0
                section = row.section_path
            yield Chunk(
                run_id=run_id,
                seq=seq,
                parent=parent,
                ordinal=row.ordinal,
                start_char=start,
                end_char=end,
            )
            size += end - start - overlap
            seq += 1
