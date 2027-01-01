"""研究材料只在本机读取，保留空单元格和原始位置。"""

import csv
from contextlib import closing
from io import BytesIO, StringIO
from pathlib import Path
from threading import Lock
from zipfile import ZipFile

import pypdfium2 as pdfium
from docx import Document
from docx.table import Table
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from PIL import Image

from app.core.exceptions import BusinessError, fail

PDF_LOCK = Lock()


def checked(condition):
    if not condition:
        fail(422, "MATERIAL_LIMIT", "材料过长或结构过大，请拆分后导入")


def decode(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("gb18030")
    if "\0" in text:
        raise ValueError
    return text


def sheet_rows(rows):
    result = []
    total = 0
    for index, row in enumerate(rows):
        total += len(row)
        checked(index < 5000 and len(row) <= 100 and total <= 100000)
        result.append([None if v is None or v == "" else str(v) for v in row])
    width = max(map(len, result), default=0)
    for row in result:
        row.extend([None] * (width - len(row)))
    return result


def word_content(data):
    segments = []
    paragraph = table = cells = 0
    nested = False
    for block in Document(BytesIO(data)).iter_inner_content():
        if not isinstance(block, Table):
            paragraph += 1
            if block.text.strip():
                segments.append({"paragraph": paragraph, "text": block.text})
            continue
        table += 1
        checked(len(block.rows) <= 5000 and len(block.columns) <= 100)
        for i, row in enumerate(block.rows, 1):
            values = {}
            for j, cell in enumerate(row.cells, row.grid_cols_before + 1):
                cells += 1
                checked(cells <= 100000)
                nested = nested or bool(cell.tables)
                values[f"{get_column_letter(j)}{i}"] = cell.text.strip() or None
            if any(values.values()):
                # 行列坐标随节选进入模型，空值和实测的零分开表示。
                text = " | ".join(f"{k}={v or '（空）'}" for k, v in values.items())
                segments.append(
                    {
                        "table": table,
                        "row": i,
                        "cells": values,
                        "text": f"表{table} {text}",
                    }
                )
    if not segments:
        return "failed", {"warning": "未读取到文字，请手动补录"}
    result = {"segments": segments}
    if nested:
        result["warning"] = "未读取嵌套表格，请核对并补录"
    return "document", result


def extract(name, data):
    ext = Path(name).suffix.lower()
    try:
        if ext in (".docx", ".xlsx"):
            with ZipFile(BytesIO(data)) as z:
                checked(
                    len(z.filelist) < 3000
                    and sum(f.file_size for f in z.filelist) <= 64000000
                )
        if ext in (".png", ".jpg", ".jpeg"):
            with Image.open(BytesIO(data), formats=["PNG", "JPEG"]) as image:
                mime = Image.MIME[image.format]
                image.verify()
            return "image", {"mime": mime}
        if ext in (".csv", ".xlsx"):
            if ext == ".csv":
                sheets = {"CSV": sheet_rows(csv.reader(StringIO(decode(data))))}
            else:
                book = load_workbook(
                    BytesIO(data), read_only=True, data_only=True, keep_links=False
                )
                try:
                    checked(len(book.worksheets) <= 20)
                    sheets = {}
                    for sheet in book.worksheets:
                        checked(
                            (sheet.max_column or 0) <= 100
                            and (sheet.max_row or 0) <= 5000
                        )
                        sheets[sheet.title] = sheet_rows(sheet.values)
                        checked(
                            sum(len(row) for rows in sheets.values() for row in rows)
                            <= 100000
                        )
                finally:
                    book.close()
            if not any(sheets.values()):
                raise ValueError
            return "table", {"sheets": sheets}
        if ext == ".pdf":
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise ValueError
            with PDF_LOCK, pdfium.PdfDocument(data) as doc:
                checked(len(doc) <= 500)
                parts = []
                for page in doc:
                    with closing(page.get_textpage()) as text:
                        parts.append(text.get_text_bounded().strip())
                    page.close()
            key = "page"
        elif ext == ".docx":
            return word_content(data)
        elif ext in (".txt", ".md"):
            checked(len(data) <= 12000000)
            parts = decode(data).splitlines()
            key = "paragraph"
        else:
            fail(
                422,
                "UNSUPPORTED_FILE",
                "请上传 TXT、MD、DOCX、PDF、CSV、XLSX、PNG 或 JPEG",
            )
        segments = [{key: i, "text": s} for i, s in enumerate(parts, 1) if s.strip()]
        if not segments:
            return "scan" if ext == ".pdf" else "failed", {
                "warning": "未读取到文字，请手动补录"
            }
        result = {"segments": segments}
        if ext == ".pdf" and len(parts) > len(segments):
            result["warning"] = "部分页面未读取到文字，请按页核对并补录"
        return "document", result
    except BusinessError:
        raise
    except Exception:  # noqa: BLE001  文件解析器的异常不向用户暴露内部路径
        return "failed", {"warning": "本地读取失败，请检查文件格式、加密状态或手动补录"}
