"""从统一的文稿块生成原生 Word 元素和可分页 PDF。"""

import re
from html import escape
from io import BytesIO

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.platypus import (
    Flowable,
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Table,
    TableStyle,
)

FONT = "STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(FONT))


def element(parent, name, **attributes):
    child = OxmlElement(name)
    for key, value in attributes.items():
        child.set(qn("w:" + key), value)
    parent.append(child)
    return child


def equation(paragraph, parts):
    def run(parent, text):
        element(element(parent, "m:r"), "m:t").text = text

    prefix, top, bottom = parts
    math = element(paragraph._p, "m:oMath")
    run(math, prefix)
    if top:
        fraction = element(math, "m:f")
        run(element(fraction, "m:num"), top)
        run(element(fraction, "m:den"), bottom)


def word(blocks):
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(1)
    for name, size in [
        ("Normal", 12),
        ("Title", 18),
        ("Heading 1", 15),
        ("Heading 2", 14),
        ("Heading 3", 13),
    ]:
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        fonts = style.element.get_or_add_rPr().rFonts
        fonts.set(qn("w:eastAsia"), "宋体")
        for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme"):
            fonts.attrib.pop(qn("w:" + attr), None)
        style.paragraph_format.space_before = Pt(6 if name.startswith("Heading") else 0)
        style.paragraph_format.space_after = Pt(4)
        style.paragraph_format.line_spacing = 1.1
    for border in doc.styles["Title"].element.xpath("./w:pPr/w:pBdr/w:bottom"):
        border.set(qn("w:val"), "nil")
    for kind, value in blocks:
        if kind == "title":
            doc.add_heading(value, 0).alignment = 1
        elif kind == "heading":
            doc.add_heading(value[1], value[0])
        elif kind == "figure":
            data, _, caption, (width, height) = value
            p = doc.add_paragraph()
            p.alignment = 1
            p.paragraph_format.keep_with_next = True
            p.add_run().add_picture(
                BytesIO(data), width=Inches(min(4, 4 * width / height))
            )
            doc.add_paragraph(caption).alignment = 1
        elif kind == "table":
            table = doc.add_table(rows=0, cols=len(value[0]))
            table.style = "Table Grid"
            for index, row in enumerate(value):
                current = table.add_row()
                if index == 0:
                    element(current._tr.get_or_add_trPr(), "w:tblHeader")
                for cell, text in zip(current.cells, row, strict=True):
                    cell.text = text
                    if index == 0:
                        element(cell._tc.get_or_add_tcPr(), "w:shd", fill="E6EDF3")
                        cell.paragraphs[0].paragraph_format.keep_with_next = True
        elif kind == "formula":
            p = doc.add_paragraph()
            p.alignment = 1
            equation(p, value)
        else:
            p = doc.add_paragraph(value)
            if kind == "missing":
                p.runs[0].bold = True
    output = BytesIO()
    doc.save(output)
    return output.getvalue()


class Equation(Flowable):
    def __init__(self, parts):
        super().__init__()
        self.prefix, self.top, self.bottom = parts
        self.height = 36 if self.top else 24
        self.hAlign = "CENTER"
        self.left = pdfmetrics.stringWidth(self.prefix, "Times-Italic", 13)
        self.right = (
            max(pdfmetrics.stringWidth(s, "Times-Italic", 12) for s in parts[1:]) + 6
        )
        self.width = self.left + self.right

    def draw(self):
        y = self.height / 2
        self.canv.setFont("Times-Italic", 13)
        self.canv.drawString(0, y - 4, self.prefix)
        if self.top:
            self.canv.setFont("Times-Italic", 12)
            self.canv.line(self.left, y, self.width, y)
            x = self.left + self.right / 2
            self.canv.drawCentredString(x, y + 3, self.top)
            self.canv.drawCentredString(x, y - 11, self.bottom)


def pdf(blocks):
    output = BytesIO()
    doc = SimpleDocTemplate(
        output,
        pagesize=A4,
        leftMargin=60,
        rightMargin=60,
        topMargin=48,
        bottomMargin=48,
        title=blocks[0][1],
    )
    story = []

    def paragraph(text, size=11, **kwargs):
        style = ParagraphStyle(
            "text",
            fontName=FONT,
            fontSize=size,
            leading=size * 1.45,
            wordWrap="CJK" if not text.isascii() else None,
            spaceAfter=5,
            **kwargs,
        )
        # 西文字体按字形宽度排版，避免中文字体替代拉丁字母时出现异常字距。
        markup = re.sub(
            r"[ -~]+",
            lambda match: '<font name="Times-Roman">' + match.group() + "</font>",
            escape(text, quote=False),
        )
        return Paragraph(markup.replace("\n", "<br/>"), style)

    for kind, value in blocks:
        if kind == "title":
            story.append(paragraph(value, 19, alignment=1, keepWithNext=True))
        elif kind == "heading":
            story.append(
                paragraph(value[1], 16 - value[0], spaceBefore=6, keepWithNext=True)
            )
        elif kind == "figure":
            data, _, caption, (width, height) = value
            ratio = min(280 / width, 320 / height)
            image = Image(BytesIO(data), width * ratio, height * ratio)
            story.append(KeepTogether([image, paragraph(caption, 10, alignment=1)]))
        elif kind == "table":
            rows = [[paragraph(text, 10) for text in row] for row in value]
            story.append(
                Table(
                    rows,
                    colWidths=[(doc.width - 12) / len(rows[0])] * len(rows[0]),
                    repeatRows=1,
                    style=TableStyle(
                        [
                            ("BACKGROUND", (0, 0), (-1, 0), "#E6EDF3"),
                            ("GRID", (0, 0), (-1, -1), 0.5, "#BACAD6"),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ]
                    ),
                )
            )
        elif kind == "formula":
            story.append(Equation(value))
        else:
            story.append(
                paragraph(
                    value, textColor="#953C1A" if kind == "missing" else "#141E28"
                )
            )
    doc.build(story)
    return output.getvalue()
