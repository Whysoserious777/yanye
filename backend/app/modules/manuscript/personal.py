"""在文稿选中的固定版本内逐份检索，只保留各单元靠前的个人材料。"""

from heapq import nlargest

from .lexical import tokens


def passages(item):
    def split(text, label):
        for start in range(0, len(text), 720):
            part = text[start : start + 800]
            if part.strip():
                yield {
                    "location": f"{label} · 字符 {start + 1}–{start + len(part)}",
                    "text": part,
                }
            if start + 800 >= len(text):
                break

    yield from split(item.get("text", ""), "正文或补录")
    yield from split(item.get("caption", ""), "图题")
    for i, segment in enumerate(item.get("segments", []), 1):
        label = f"片段 {i}"
        if segment.get("page"):
            label = f"第 {segment['page']} 页"
        elif segment.get("paragraph"):
            label = f"第 {segment['paragraph']} 段"
        elif segment.get("table"):
            label = f"表 {segment['table']} 第 {segment['row']} 行"
        yield from split(segment["text"], label)
    if "mapping" in item:
        mapping = item["mapping"]
        cells = item["cells"]
        for i in range(0, len(cells), 12):
            group = cells[i : i + 12]
            # 仅传用户确认的指标列，超长值不截成另一个数值。
            rows = [
                dict(c, value=None, omitted=True) if len(c["value"] or "") > 80 else c
                for c in group
            ]
            yield {
                "location": f"{mapping['sheet']} · {group[0]['cell']}–{group[-1]['cell']}",
                "metric": mapping["metric"],
                "unit": mapping["unit"],
                "cells": rows,
            }


def select(source, topics, goal, chapter, category):
    queries = goal.get("material_queries") or []
    common = set(
        tokens(chapter["title"] + " " + chapter["focus"] + " " + goal["query"])
    )
    # 只有一个单元时，模型返回的多条互补短语均属于该单元。
    if len(topics) == 1 and queries:
        queries = [" ".join(queries)]
    terms = [
        set(tokens(topic + " " + (queries[i] if len(queries) == len(topics) else "")))
        for i, topic in enumerate(topics)
    ]
    best = [[] for _ in topics]
    for number, item in enumerate(source(), 1):
        label = set(tokens(item["name"]))
        local = [[] for _ in topics]
        for row in passages(item):
            words = set(
                tokens(
                    row.get("text", "")
                    + " "
                    + (row["location"] if "cells" in row else "")
                    + " "
                    + row.get("metric", "")
                    + " "
                    + row.get("unit", "")
                )
            )
            if "cells" in row:
                words.update(c["cell"].lower() for c in row["cells"])
            for i, query in enumerate(terms):
                score = (
                    4 * len(query & words)
                    + 2 * len(query & label)
                    + len(common & (words | label))
                )
                if not score:
                    continue
                if item["role"] == "experiment" and category == "experiment":
                    score += 2
                elif item["role"] == "idea" and category in {"intro", "discussion"}:
                    score += 1
                if score:
                    entry = {
                        **row,
                        "source": f"M{number}",
                        "role": item["role"],
                        "name": item["name"],
                        "revision": item["revision"],
                    }
                    local[i] = nlargest(
                        2, [*local[i], (score, entry)], key=lambda x: x[0]
                    )
        for i, rows in enumerate(local):
            if len(rows) == 2:
                rows[1] = (rows[1][0] * 0.7, rows[1][1])
            best[i] = nlargest(4, best[i] + rows, key=lambda x: x[0])
    return [[row for _, row in group] for group in best]
