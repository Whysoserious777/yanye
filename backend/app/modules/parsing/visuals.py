"""仅保留原页坐标，图片和矢量表格从私有 PDF 按需渲染。"""

import re
from collections import defaultdict
from io import BytesIO
from threading import Lock

import pypdfium2 as pdfium
from PIL import Image, ImageChops

# PDFium 在单进程内不可并发调用。
lock = Lock()
caption = re.compile(
    r"(?im)^[ \t]*(fig(?:ure)?\.?\s*\d+[.:]|table\s+(?:\d+[:.]|[IVX]+[ \t]*\r?$)|[图表]\s*\d+[：:.\s])"
)


def crop(path, meta):
    with lock, pdfium.PdfDocument(path) as doc:
        page = doc[meta["page"] - 1]
        try:
            w, h = page.get_size()
            x, y, r, b = meta["box"]
            scale = min(3, 2600 / max(w, h))
            bitmap = page.render(
                scale=scale,
                crop=(
                    x * w / 1000,
                    (1000 - b) * h / 1000,
                    (1000 - r) * w / 1000,
                    y * h / 1000,
                ),
            )
            try:
                image = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()
    bounds = ImageChops.difference(
        image, Image.new("RGB", image.size, "white")
    ).getbbox()
    if bounds:
        image = image.crop(bounds)
    buf = BytesIO()
    image.save(buf, format="JPEG", quality=92, subsampling=0)
    return buf.getvalue()


def markers(page):
    t = page.get_textpage()
    w, h = page.get_size()
    try:
        raw = t.get_text_range()
        for match in caption.finditer(raw):
            token = match[1].strip()
            search = t.search(token)
            try:
                # 使用 PDFium 字符索引，避免连字和换行导致坐标偏移。
                offset = raw[: match.start(1)].lower().count(token.lower())
                hit = search.get_next()
                for _ in range(offset):
                    if not hit:
                        break
                    hit = search.get_next()
                if hit:
                    left, _, _, top = t.get_charbox(hit[0])
                    yield (
                        round(1000 * (1 - top / h)),
                        round(1000 * left / w),
                        "table"
                        if token.lower().startswith(("table", "表"))
                        else "image",
                    )
            finally:
                search.close()
    finally:
        t.close()


def recover(path, rows):
    """旧解析仅补坐标。连续的多子图共用一个原页裁剪，避免切开坐标轴。"""
    pages = defaultdict(list)
    for row in rows:
        if row.bbox and row.page_no:
            pages[row.page_no].append(row)
    visuals = []
    with lock, pdfium.PdfDocument(path) as doc:
        for n, lines in pages.items():
            if n > len(doc):
                continue
            page = doc[n - 1]
            try:
                hits = sorted(set(markers(page)))
            finally:
                page.close()
            if not hits:
                continue
            dual = (
                any(r.bbox[2] < 510 for r in lines)
                and any(r.bbox[0] >= 490 for r in lines)
                and not any(r.bbox[2] - r.bbox[0] > 650 for r in lines)
            )
            for y, x, kind in hits:
                left, right = 35, 965
                if dual and (kind == "table" or x < 330 or x >= 495):
                    left, right = (35, 498) if x < 495 else (498, 965)
                col = [r for r in lines if left < sum(r.bbox[::2]) / 2 < right]
                if not col:
                    continue
                above = [r for r in col if r.bbox[3] <= y]
                below = [r for r in col if r.bbox[1] > y + 8]
                same = next(
                    (
                        r
                        for r in col
                        if abs(r.bbox[1] - y) < 10 and caption.match(r.text)
                    ),
                    None,
                )
                if any(r is not same and r.bbox[1] - 3 <= y < r.bbox[3] for r in col):
                    continue
                top = max([r.bbox[3] for r in above] + [48])
                bottom = min([r.bbox[1] for r in below] + [955])
                if kind == "table":
                    top = max(top, y - 4)
                    bottom = min(
                        [
                            yy - 4
                            for yy, xx, k in hits
                            if k == "table" and left <= xx < right and yy > y + 20
                        ]
                        + [bottom]
                    )
                else:
                    bottom = min(
                        [yy - 4 for yy, xx, k in hits if k == "table" and yy > y + 12]
                        + [bottom]
                    )
                    if same:
                        bottom = same.bbox[1]
                if bottom - top < 42:
                    continue
                anchor = same or min(below, key=lambda r: r.ordinal, default=None)
                if anchor is None and not above:
                    continue
                number = (
                    anchor.ordinal
                    if anchor
                    else max(above, key=lambda r: r.bbox[3]).ordinal
                )
                meta = {
                    "page": n,
                    "box": [left, top, right, bottom],
                    "kind": kind,
                    "anchor": number,
                    "after": not anchor,
                    "legacy": True,
                }
                if meta not in visuals:
                    visuals.append(meta)
    return visuals


def references(path, rows):
    """旧清单可能只留下参考文献标题，利用连续编号定位缺失的原文栏。"""
    heading = next(
        (
            r
            for r in rows
            if r.text.strip().lower() in ("references", "bibliography", "参考文献")
        ),
        None,
    )
    if not heading or not heading.page_no or not heading.bbox:
        return []
    if any(re.match(r"^\s*(?:\[\d+\]|\d+\.)", r.text) for r in rows[heading.ordinal :]):
        return []
    if any(
        len(r.text) > 100
        and not re.search(
            r"received|degree|professor|university|IEEE", r.text, re.IGNORECASE
        )
        for r in rows[heading.ordinal :]
    ):
        return []
    found = []
    with lock, pdfium.PdfDocument(path) as doc:
        for n in range(heading.page_no, min(len(doc), heading.page_no + 40) + 1):
            page = doc[n - 1]
            t = page.get_textpage()
            try:
                s = t.get_text_range()
                w, h = page.get_size()
                marks = []
                for m in list(
                    re.finditer(r"(?m)^[ \t]*(\[\d{1,4}\]|\d{1,4}\.)[ \t]", s)
                )[:160]:
                    token = m[1]
                    search = t.search(token)
                    try:
                        hit = search.get_next()
                        for _ in range(s[: m.start(1)].count(token)):
                            if hit:
                                hit = search.get_next()
                        if not hit:
                            continue
                        x, _, _, y = t.get_charbox(hit[0])
                        x, y = int(x / w * 1000), int(1000 - y / h * 1000)
                        if x < 230 or 490 < x < 630:
                            marks.append((x, y))
                    finally:
                        search.close()
                if not marks:
                    break
                dual = any(x > 490 for x, y in marks) or any(
                    v["box"][2] == 498 for v in found
                )
                for left, right in [(55, 498), (498, 945)] if dual else [(70, 930)]:
                    ys = [y for x, y in marks if left <= x < right]
                    if not ys:
                        continue
                    top = min(ys) - 6
                    if dual and left == 498:
                        top = min(top, 70)
                    bottom = min(
                        [
                            r.bbox[1] - 5
                            for r in rows[heading.ordinal :]
                            if r.page_no == n
                            and r.bbox
                            and left < r.bbox[0] < right
                            and r.bbox[1] > max(ys)
                        ]
                        + [950 if dual else 868]
                    )
                    if bottom > top >= 0:
                        found.append(
                            {
                                "page": n,
                                "box": [left, top, right, bottom],
                                "kind": "references",
                                "anchor": heading.ordinal,
                                "after": True,
                                "legacy": True,
                            }
                        )
            finally:
                t.close()
                page.close()
    return found
