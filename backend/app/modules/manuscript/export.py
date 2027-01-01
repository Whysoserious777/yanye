"""将指定版本的快照转成独立下载文件，全程只读，不访问外部服务。"""

import re
from io import BytesIO

from PIL import Image

from .citations import Citation, number_citations
from .office import pdf, word
from .sources import latex, markdown

RENDERERS = {"md": markdown, "docx": word, "pdf": pdf, "latex": latex}


def reference(row, style):
    author, title, year = [
        str(row.get(key) or "").strip() for key in ("author", "title", "year")
    ]
    if not all([author, title, year]):
        raise ValueError("请补录引用文献的作者、标题和年份")
    journal = str(row.get("journal") or "").strip()
    if style == "ieee":
        source = f"{journal}, " if journal else ""
        return f"{author}, “{title},” {source}{year}."
    source = f"[J]. {journal}, " if journal else "[Z]. "
    return f"{author}. {title}{source}{year}."


def formula(source):
    # 四种格式共用的基础算式及单分式，禁止透传任意 TeX 指令。
    term = r"[a-zA-Z0-9 +*/=().-]+"
    match = re.fullmatch(rf"({term})?\\frac\{{({term})\}}\{{({term})\}}", source)
    if match:
        prefix, top, bottom = match.groups()
        return prefix or "", top, bottom
    if source.strip() and re.fullmatch(term, source):
        return source, "", ""
    raise ValueError("暂仅支持基础算式与单分式")


def blocks(snapshot, style):
    if style not in ("gbt7714", "ieee"):
        raise ValueError("不支持的引用格式")
    citations = [
        part
        for kind, *parts in snapshot["blocks"]
        if kind == "paragraph"
        for part in parts
        if isinstance(part, Citation)
    ]
    numbers, papers = number_citations(citations)
    english = snapshot.get("language", "zh") == "en"
    yield "title", snapshot["title"]
    for lang in ("en", "zh") if english else ("zh", "en"):
        if text := snapshot["abstracts"].get(lang):
            yield "abstract", ("Abstract  " if lang == "en" else "摘要　") + text
        if words := snapshot["abstracts"].get(lang + "_keywords"):
            yield "abstract", ("Keywords  " if lang == "en" else "关键词　") + words
    for block in snapshot["blocks"]:
        match block:
            case ("paragraph", *parts):
                yield (
                    "paragraph",
                    "".join(
                        f"[{numbers[p.node_id]}]" if isinstance(p, Citation) else p
                        for p in parts
                    ),
                )
            case ("heading", level, text) if level in (1, 2, 3):
                yield "heading", (level, text)
            case ("missing", text):
                yield "missing", text
            case ("table", rows, _) if rows and rows[0]:
                if any(len(row) != len(rows[0]) for row in rows):
                    raise ValueError("表格列数不一致")
                yield "table", rows
            case ("figure", key, caption):
                data = snapshot["assets"].get(key)
                if not data:
                    raise ValueError("缺少插图")
                with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as img:
                    suffix = "png" if img.format == "PNG" else "jpg"
                    size = img.size
                    img.verify()
                yield "figure", (data, suffix, caption, size)
            case ("formula", source):
                yield "formula", formula(source)
            case _:
                raise ValueError("无法导出的文稿块")
    if papers:
        yield "heading", (1, "References" if english else "参考文献")
    for index, paper in enumerate(papers, 1):
        entry = reference(snapshot["references"].get(paper, {}), style)
        yield "reference", f"[{index}] {entry}"


def export_manuscript(snapshot, format: str, style: str = "gbt7714") -> bytes:
    if format not in RENDERERS:
        raise ValueError("不支持的导出格式")
    return RENDERERS[format](list(blocks(snapshot, style)))
