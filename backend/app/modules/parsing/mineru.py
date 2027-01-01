import json
import os
import re
import ssl
import time
from io import BytesIO
from zipfile import ZipFile

from app.infrastructure.http import PublicConnection, validate_url

from .tables import table_cells

API = "https://mineru.net/api/v4/"
STORAGE = {
    "mineru.oss-cn-shanghai.aliyuncs.com",
    "cdn-mineru.openxlab.org.cn",
    "cdn-mineru.oss-cn-shanghai.aliyuncs.com",
}


class Problem(Exception):
    pass


def transfer(method, url, body=None, *, api=False, limit=1048576):
    p = validate_url(url)
    headers = {"Accept-Encoding": "identity"}
    if api:
        if p.hostname != "mineru.net":
            raise Problem("INVALID_ENDPOINT")
        token = os.environ.get("MINERU_TOKEN", "").strip()
        if not token:
            raise Problem("MINERU_NOT_CONFIGURED")
        headers["Authorization"] = "Bearer " + token
        headers["Content-Type"] = "application/json"
    elif p.hostname not in STORAGE:
        raise Problem("INVALID_ENDPOINT")
    # 签名地址不转发平台凭据，也不跟随重定向。
    conn = PublicConnection(
        p.hostname, timeout=15, context=ssl.create_default_context()
    )
    end = time.monotonic() + 45
    try:
        conn.request(method, p.path + ("?" + p.query if p.query else ""), body, headers)
        with conn.getresponse() as response:
            if response.status == 429:
                raise Problem("RATE_LIMIT")
            if response.status not in (200, 201, 204):
                raise Problem("MINERU_HTTP")
            buf = bytearray()
            while chunk := response.read1(65536):
                if len(buf) + len(chunk) > limit or time.monotonic() > end:
                    raise Problem("RESULT_LIMIT")
                buf.extend(chunk)
            return bytes(buf)
    finally:
        conn.close()


def call(route, body=None):
    result = json.loads(
        transfer(
            "POST" if body else "GET",
            API + route,
            json.dumps(body).encode() if body else None,
            api=True,
        )
    )
    if result.get("code") != 0:
        raise Problem("MINERU_REJECTED")
    return result["data"]


def prepare():
    record = call(
        "file-urls/batch", {"files": [{"name": "paper.pdf"}], "model_version": "vlm"}
    )
    batch = record["batch_id"]
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", batch):
        raise Problem("INVALID_BATCH")
    return batch, record["file_urls"][0]


def upload(url, body):
    transfer("PUT", url, body)


def poll(batch):
    result = call("extract-results/batch/" + batch)["extract_result"]
    if not result:
        return None
    (item,) = result
    if item["state"] == "failed":
        raise Problem("PARSE_FAILED")
    if item["state"] == "waiting-file":
        return "waiting-file"
    if item["state"] != "done":
        return None
    return paragraphs(transfer("GET", item["full_zip_url"], limit=64 * 1024**2))


class Parsed(list):
    def __init__(self):
        super().__init__()
        self.visuals = []


def paragraphs(raw):
    # 只读取结构化清单，不解压文件到磁盘，不猜测缺失的原页。
    with ZipFile(BytesIO(raw)) as archive:
        files = [
            f for f in archive.infolist() if f.filename.endswith("content_list.json")
        ]
        if len(files) != 1 or files[0].file_size > 12 * 1024**2:
            raise Problem("INVALID_RESULT")
        blocks = json.loads(archive.read(files[0]))
    rows = Parsed()
    sections = {}
    last_page = 0
    if not isinstance(blocks, list) or len(blocks) > 50000:
        raise Problem("INVALID_RESULT")
    for block in blocks:
        kind = block.get("type")
        visual = kind in ("image", "table")
        text = block.get("text")
        if visual:
            cells = table_cells(block.get("table_body"))
            captions = block.get(kind + "_caption") or block.get("table_caption") or []
            if isinstance(captions, str):
                captions = [captions]
            text = "\n".join(
                s.strip() for s in captions if isinstance(s, str) and s.strip()
            )
            # 新解析的图注作为普通段落参与翻译，originalCaption 仅旧解析数据使用。
            if (
                cells
                or block.get("table_caption")
                or re.match(
                    r"^(?:table\s+(?:\d+|[IVXLCDM]+)\b|表\s*[一二三四五六七八九十\d]+)",
                    text,
                    re.IGNORECASE,
                )
            ):
                kind = "table"
            labelled = bool(text)
            text = text or ("原文图片" if kind == "image" else "原文表格")
        elif kind == "list" and isinstance(block.get("list_items"), list):
            text = "\n".join(s for s in block["list_items"] if isinstance(s, str))
        elif kind == "ref_text":
            text = text or block.get("ref_text")
        if (
            kind not in ("text", "equation", "image", "table", "list", "ref_text")
            or not isinstance(text, str)
            or not text.strip()
        ):
            continue
        idx = block.get("page_idx")
        page = idx + 1 if type(idx) is int and 0 <= idx < 100000 else None
        if page and page < last_page:
            page = None
        if page:
            last_page = page
        level = block.get("text_level")
        if type(level) is int and 1 <= level <= 8:
            sections = {k: v for k, v in sections.items() if k < level}
            sections[level] = text.strip()[:160]
        box = block.get("bbox")
        if not (
            isinstance(box, list)
            and len(box) == 4
            and all(type(n) in (float, int) and 0 <= n <= 1000 for n in box)
            and box[0] < box[2]
            and box[1] < box[3]
        ):
            box = None
        if kind == "ref_text" or (
            kind == "list" and block.get("sub_type") in ("ref_text", "reference")
        ):
            rows.visuals.append(
                {"kind": "ref_text", "anchor": len(rows) + 1, "labelled": False}
            )
        if visual:
            rows.visuals.append(
                {
                    "page": page,
                    "box": box,
                    "kind": kind,
                    "anchor": len(rows) + 1,
                    "after": False,
                    "labelled": labelled,
                    **({"cells": cells} if cells else {}),
                }
            )
        rows.append(
            {
                "ordinal": len(rows) + 1,
                "page_no": page,
                "section_path": " / ".join(sections.values()),
                "bbox": box,
                "text": text.strip(),
            }
        )
    if not rows:
        raise Problem("NO_TEXT")
    return rows
