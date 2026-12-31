import re

from .model import Chunk

STRATEGY = "section-2000-480-v1"
BOUNDARY = re.compile(r"[。！？；\n]|[.!?;](?=\s)")


def split(text, limit=480):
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


def chunks(run_id, rows):
    # 同一父块的有序子块共同描述父块的精确原文范围。
    parent = size = seq = 0
    section = None
    for row in rows:
        for start, end in split(row.text):
            if not parent or row.section_path != section or size + end - start > 2000:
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
            size += end - start
            seq += 1
