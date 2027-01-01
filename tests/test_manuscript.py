"""第五阶段的合成样稿和引用验收，不读取用户论文。"""

import re
from base64 import b64encode
from copy import deepcopy
from html import unescape
from io import BytesIO
from zipfile import ZipFile

import pypdfium2 as pdfium
import pytest
from app.modules.manuscript.citations import Citation, number_citations
from app.modules.manuscript.export import export_manuscript
from docx import Document
from PIL import Image, ImageDraw


@pytest.fixture
def sample_manuscript():
    """同一份中文实证样稿供四个导出器复用，题录与材料均为测试数据。"""
    image = Image.new("RGB", (360, 100), "white")
    draw = ImageDraw.Draw(image)
    for x, label in [(10, "A"), (230, "B")]:
        draw.rectangle((x, 10, x + 120, 90), fill="#dceaf7", outline="#174166")
        draw.text((x + 60, 50), label, anchor="mm", font_size=28, fill="#174166")
    draw.line((130, 50, 230, 50), fill="#174166", width=3)
    draw.polygon([(230, 50), (215, 43), (215, 57)], fill="#174166")
    png = BytesIO()
    image.save(png, format="PNG")
    gap = "待补充：实验结果表"
    return {
        "title": "分步验证方案（合成样稿）",
        "abstracts": {
            "zh": f"设计两步验证流程。{gap}",
            "en": "Two-step protocol. Results pending.",
        },
        "references": {
            "b": {"author": "B. Test", "title": "A & B: Test_2", "year": 2025},
            "a": {"author": "测试甲", "title": "验证流程示例", "year": 2024},
        },
        "assets": {"flow.png": png.getvalue()},
        "blocks": [
            ("heading", 1, "方法"),
            (
                "paragraph",
                "先筛选",
                Citation("n1", "a", "a-p2"),
                "，再复核",
                Citation("n2", "b", "b-p5"),
                "。",
            ),
            ("figure", "flow.png", "图 1　筛选 A 与复核 B"),
            ("heading", 2, "实验设置"),
            (
                "table",
                [["参数", "计划值"], ["抽样率", "12.50%"]],
                "方案.xlsx#设置!A1:B2",
            ),
            ("formula", r"p = \frac{k}{n}"),
            ("heading", 1, "结果"),
            ("missing", gap),
            ("heading", 1, "讨论"),
            ("paragraph", "对照已有流程", Citation("n3", "a", "a-p9"), "。"),
            ("missing", gap),
            ("heading", 1, "结论"),
            ("missing", gap),
        ],
    }


def test_snapshot_citations(sample_manuscript):
    original = deepcopy(sample_manuscript)
    items = [
        part
        for block in sample_manuscript["blocks"]
        for part in block
        if isinstance(part, Citation)
    ]
    assert number_citations(items) == ({"n1": 1, "n2": 2, "n3": 1}, ["a", "b"])
    assert number_citations([items[1], items[0], items[2]]) == (
        {"n2": 1, "n1": 2, "n3": 2},
        ["b", "a"],
    )
    assert [item.evidence_id for item in items] == ["a-p2", "b-p5", "a-p9"]
    assert sample_manuscript == original


def test_independent_manuscripts():
    assert number_citations([]) == ({}, [])
    for paper in ("a", "b"):
        assert number_citations([Citation("n1", paper, "p1")]) == ({"n1": 1}, [paper])


@pytest.mark.parametrize("node,paper", [("n1", "b"), (" ", "a"), ("n2", "")])
def test_invalid_citations(node, paper):
    with pytest.raises(ValueError):
        number_citations([Citation("n1", "a", "p1"), Citation(node, paper, "p2")])


def review(sample):
    """英文综述不使用个人实验材料。"""
    sample["language"] = "en"
    sample["title"] = "A Review of Screening Protocols"
    sample["abstracts"] = {
        "en": "We compare two screening protocols and identify an evidence gap.",
        "zh": "比较两种筛选流程，指出尚缺的证据。",
    }
    sample["blocks"] = [
        ("heading", 1, "Scope"),
        (
            "paragraph",
            "We compare screening ",
            Citation("n1", "a", "a-p2"),
            " with verification ",
            Citation("n2", "b", "b-p5"),
            ".",
        ),
        ("figure", "flow.png", "Figure 1. Screening and verification"),
        ("heading", 2, "Comparison"),
        ("table", [["Step", "Purpose"], ["A", "Screen"], ["B", "Verify"]], None),
        ("formula", r"p = \frac{k}{n}"),
        ("heading", 1, "Limitations"),
        (
            "paragraph",
            "The first protocol ",
            Citation("n3", "a", "a-p9"),
            " leaves the verification criterion open.",
        ),
        ("missing", "Evidence needed for the comparison."),
    ]
    return sample


def read_output(fmt, data, image):
    if fmt == "md":
        text = data.decode()
        assert b64encode(image).decode() in text and "## " in text
        assert r"p = \frac{k}{n}" in text and "| --- | --- |" in text
        return unescape(text)
    if fmt == "pdf":
        with pdfium.PdfDocument(data) as doc:
            assert len(doc) >= 1
            return "\n".join(p.get_textpage().get_text_range() for p in doc)
    if fmt == "docx":
        doc = Document(BytesIO(data))
        assert len(doc.inline_shapes) == len(doc.tables) == 1
        assert doc.element.xpath("//m:f/m:num/m:r/m:t")[0].text == "k"
        assert doc.element.xpath("//m:f/m:den/m:r/m:t")[0].text == "n"
        assert {"Heading 1", "Heading 2"} <= {p.style.name for p in doc.paragraphs}
        return "\n".join(doc.element.xpath("//w:t/text()"))
    with ZipFile(BytesIO(data)) as package:
        text = package.read("main.tex").decode()
        assert r"\input{references.tex}" in text and r"\frac{k}{n}" in text
        assert r"\begin{tabularx}" in text
        name = next(n for n in package.namelist() if n.startswith("images/"))
        assert package.read(name) == image and name in text
        return (text + package.read("references.tex").decode()).replace("\\", "")


@pytest.mark.parametrize("fmt", ["md", "docx", "pdf", "latex"])
@pytest.mark.parametrize("style", ["ieee", "gbt7714"])
@pytest.mark.parametrize("english", [False, True])
def test_export(sample_manuscript, fmt, style, english):
    sample = review(sample_manuscript) if english else sample_manuscript
    original = deepcopy(sample)
    text = read_output(
        fmt, export_manuscript(sample, fmt, style), sample["assets"]["flow.png"]
    )
    assert original == sample
    assert sample["title"] in text
    assert "摘要" in text and "Abstract" in text
    assert re.findall(r"\[(\d+)\]", text) == ["1", "2", "1", "1", "2"]
    assert text.index("验证流程示例") < text.index("A & B: Test_2")
    assert ("[Z]" in text) == (style == "gbt7714")
    assert text.count("待补充：实验结果表") == (0 if english else 4)
    if english:
        assert "Evidence needed" in text and "Figure 1" in text and "Verify" in text
    else:
        assert "Results pending" in text and "12.50%" in text and "复核 B" in text


def test_export_untrusted_input(sample_manuscript):
    sample_manuscript["blocks"].append(("formula", r"\input{local}"))
    with pytest.raises(ValueError, match="算式"):
        export_manuscript(sample_manuscript, "latex")


def test_incomplete_reference(sample_manuscript):
    sample_manuscript["references"]["a"]["author"] = ""
    with pytest.raises(ValueError, match="补录"):
        export_manuscript(sample_manuscript, "docx")


@pytest.mark.parametrize("fmt", ["md", "docx", "pdf", "latex"])
def test_reordered_draft_and_snapshot(sample_manuscript, fmt):
    draft = deepcopy(sample_manuscript)
    draft["blocks"][1] = (
        "paragraph",
        "先复核",
        Citation("n2", "b", "b-p5"),
        "，再筛选",
        Citation("n1", "a", "a-p2"),
        "。",
    )
    for version, order in [(draft, "12212"), (sample_manuscript, "12112")]:
        data = export_manuscript(version, fmt)
        text = read_output(fmt, data, version["assets"]["flow.png"])
        assert re.findall(r"\[(\d+)\]", text) == list(order)
        assert (text.index("验证流程示例") < text.index("A & B: Test_2")) == (
            version is sample_manuscript
        )


def test_pdf_pagination(sample_manuscript):
    rows = [["编号", "记录"]] + [[str(i), f"row-{i}"] for i in range(100)]
    sample_manuscript["blocks"] = [("table", rows, None)]
    with pdfium.PdfDocument(export_manuscript(sample_manuscript, "pdf")) as doc:
        assert len(doc) > 1
        pages = [p.get_textpage().get_text_range() for p in doc]
        assert all("编号" in page for page in pages)
        assert "row-99" in pages[-1]
