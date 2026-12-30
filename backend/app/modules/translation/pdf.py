import re
from html import escape
from io import BytesIO

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    NextPageTemplate,
    PageBreak,
    PageTemplate,
    Paragraph,
)

font = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(font))


def markup(text):
    # 先转义全部输入，仅恢复简单上下标和换行。复杂公式保留源文本。
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"\1", text)
    text = escape(text)
    text = re.sub(
        r"&lt;(sup|sub)&gt;([^<>]*?)&lt;/\1&gt;",
        r"<\1>\2</\1>",
        text,
        flags=re.IGNORECASE,
    )
    return text.replace("\n", "<br/>")


def graphics(row, path, after, style):
    from app.modules.parsing.visuals import crop

    for v in row.get("visuals", []):
        if v["after"] != after:
            continue
        try:
            image = Image(BytesIO(crop(path, v)))
            ratio = min(475 / image.imageWidth, 610 / image.imageHeight, 1)
            image.drawWidth = image.imageWidth * ratio
            image.drawHeight = image.imageHeight * ratio
            image.spaceAfter = 10
        except Exception:  # noqa: BLE001  单张图表不可用时保留正文
            yield Paragraph("图表无法显示，请查看原文。", style)
        else:
            yield image


def render(items, path=None):
    stream = BytesIO()
    width, height = A4
    doc = BaseDocTemplate(stream, pagesize=A4, title="中文译文")
    page = items[0]["page"] or next((r["page"] for r in items if r["page"]), 1)
    story = []
    styles = [
        ParagraphStyle(
            "title" if h else "body",
            fontName=font,
            fontSize=15 if h else 11,
            leading=24 if h else 18,
            spaceAfter=10,
            wordWrap="CJK",
            textColor="#203835",
        )
        for h in (False, True)
    ]

    def footer(canvas, doc):
        canvas.setFont(font, 10)
        canvas.setFillColorRGB(0.23, 0.4, 0.36)
        canvas.drawString(56, height - 42, "中文译文")
        canvas.drawRightString(width - 56, height - 42, doc.pageTemplate.id)
        canvas.setStrokeColorRGB(0.82, 0.87, 0.85)
        canvas.line(56, height - 51, width - 56, height - 51)
        canvas.drawCentredString(width / 2, 32, str(doc.page))

    expanded = []
    for item in items:
        local = []
        extra = []
        for v in item.get("visuals", []):
            if v["page"] and v["page"] != item["page"]:
                extra.append(
                    {"page": v["page"], "visuals": [v], "heading": False, "text": ""}
                )
            else:
                local.append(v)
        expanded.extend([{**item, "visuals": local}, *extra])
    for row in expanded:
        current = row["page"] or page
        if not story or current != page:
            label = f"原文第 {current} 页"
            doc.addPageTemplates(
                PageTemplate(
                    id=label,
                    frames=[Frame(50, 48, width - 100, height - 110)],
                    onPage=footer,
                )
            )
            if story:
                story.extend([NextPageTemplate(label), PageBreak()])
            page = current
        story.extend(graphics(row, path, False, styles[0]))
        story.append(Paragraph(markup(row["text"]), styles[int(row["heading"])]))
        story.extend(graphics(row, path, True, styles[0]))
    doc.build(story)
    return stream.getvalue()
