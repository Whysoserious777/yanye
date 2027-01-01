"""课题写作接口使用隔离数据库和合成材料。"""

from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from openpyxl import Workbook
from PIL import Image
from test_stage_one import pdf, signup, success, upload, used


@pytest.fixture
def writing(api):
    auth = signup(api, "w" + uuid4().hex[:10])

    def project(title):
        return (
            "projects/"
            + success(api.post("projects", headers=auth, json={"title": title}))["id"]
        )

    return auth, project("实验组"), project("对照组")


def test_binding(api, writing):
    auth, p, q = writing
    other = signup(api, "u" + uuid4().hex[:10])
    item = success(
        api.post(p + "/materials", headers=auth, data={"name": "计划", "text": "初稿"})
    )
    path = "materials/" + item["id"]
    assert api.get(path, headers=other).status_code == 404
    newer = success(api.patch(path, headers=auth, json={"revision": 1, "text": "更新"}))
    assert (
        newer["revision"] == 2
        and success(api.get(path, headers=auth))["content"]["text"] == "初稿"
    )
    assert (
        api.patch(path, headers=auth, json={"revision": 1, "text": "冲突"}).status_code
        == 409
    )
    data = {
        "title": "第一份文稿",
        "kind": "review",
        "language": "en",
        "materials": [item["id"]],
    }
    assert api.post(q + "/manuscripts", headers=auth, json=data).status_code == 422
    first = success(api.post(p + "/manuscripts", headers=auth, json=data))
    link = "manuscripts/" + first["id"]
    assert api.get(link, headers=other).status_code == 404
    second = success(
        api.post(p + "/manuscripts", headers=auth, json={**data, "title": "第二份"})
    )
    h = {**auth, "If-Match": "1"}
    assert (
        success(api.patch(link, headers=h, json={**data, "title": "已改名"}))[
            "lock_version"
        ]
        == 2
    )
    assert api.patch(link, headers=h, json=data).status_code == 409
    assert (
        success(api.get("manuscripts/" + second["id"], headers=auth))["title"]
        == "第二份"
    )


@pytest.mark.parametrize("kind", ["xlsx", "csv"])
def test_sheet(api, writing, kind):
    auth, p, _ = writing
    if kind == "xlsx":
        book = Workbook()
        book.active.append(["私有基线"])
        sheet = book.create_sheet("改进")
        sheet.append(["名称", "准确率"])
        sheet.append(["A", None])
        sheet.append(["B", 0])
        buf = BytesIO()
        book.save(buf)
        raw = buf.getvalue()
    else:
        raw = "名称,准确率\nA,\nB,0".encode()
    row = success(
        api.post(p + "/materials", headers=auth, files={"file": ("数据." + kind, raw)})
    )
    key = "materials/" + row["id"]
    assert api.get(key + "/evidence", headers=auth).status_code == 409
    saved = success(
        api.patch(
            key,
            headers=auth,
            json={
                "revision": 1,
                "sheet": "改进" if kind == "xlsx" else "CSV",
                "header": 1,
                "column": 2,
                "metric": "准确率",
                "unit": "%",
            },
        )
    )
    result = success(api.get("materials/" + saved["id"] + "/evidence", headers=auth))
    assert result["cells"] == [
        {"cell": "B2", "value": None},
        {"cell": "B3", "value": "0"},
    ]
    assert "私有基线" not in str(result)
    assert used(api, auth) == len(raw)


def test_scan(api, writing, monkeypatch):
    from app.modules.parsing import mineru

    auth, p, _ = writing
    sent = []
    monkeypatch.setattr(mineru, "prepare", lambda: ("batch", "url"))
    monkeypatch.setattr(mineru, "upload", lambda url, body: sent.append(body))
    monkeypatch.setattr(
        mineru, "poll", lambda batch: [{"page_no": 1, "text": "识别文本"}]
    )
    raw = pdf()
    row = success(
        api.post(p + "/materials", headers=auth, files={"file": ("扫描.pdf", raw)})
    )
    assert row["kind"] == "scan"
    key = "materials/" + row["id"]
    request = {"revision": 1, "mode": "mineru"}
    assert api.post(key + "/parse", headers=auth, json=request).status_code == 409
    assert not sent
    permit = success(
        api.post(key + "/approval", headers=auth, json={"revision": 1, "consent": True})
    )
    request.update(permit)
    assert success(api.post(key + "/parse", headers=auth, json=request))["pending"]
    assert api.post(key + "/parse", headers=auth, json=request).status_code == 409
    assert (
        success(api.post(key + "/poll", headers=auth))["content"]["segments"][0]["page"]
        == 1
    )
    assert sent == [raw]
    success(upload(api, auth, raw))
    assert used(api, auth) == len(raw)
    assert len(success(api.get("me/storage", headers=auth))["items"]) == 1


def test_docx_table_order_and_cells(api, writing):
    auth, project, _ = writing
    doc = Document()
    doc.add_paragraph("实验结果")
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).text = "准确率"
    table.cell(1, 0).text = "97%"
    table.cell(1, 2).text = "0"
    doc.add_paragraph("结论")
    output = BytesIO()
    doc.save(output)
    files = {"file": ("报告.docx", output.getvalue())}
    item = success(api.post(project + "/materials", headers=auth, files=files))
    assert item["ready"]
    before, header, result, after = item["content"]["segments"]
    assert before == {"paragraph": 1, "text": "实验结果"}
    assert after == {"paragraph": 2, "text": "结论"}
    assert header["cells"]["A1"] == "准确率"
    assert result["table"] == 1 and result["row"] == 2
    assert result["cells"] == {"A2": "97%", "B2": None, "C2": "0"}
    assert "A2=97%" in result["text"] and "C2=0" in result["text"]


def test_image_docx_quota(api, writing, monkeypatch):
    from app.modules.manuscript import service

    auth, p, _ = writing
    buf = BytesIO()
    Image.new("RGB", (20, 20)).save(buf, "PNG")
    item = success(
        api.post(
            p + "/materials", headers=auth, files={"file": ("图.png", buf.getvalue())}
        )
    )
    assert item["kind"] == "image"
    path = "materials/" + item["id"]
    assert api.get(path + "/file", headers=auth).content == buf.getvalue()
    assert "segments" not in item["content"]
    doc = Document()
    doc.add_paragraph("")
    doc.add_paragraph("说明")
    output = BytesIO()
    doc.save(output)
    files = {"file": ("说明.docx", output.getvalue())}
    monkeypatch.setattr(service, "STORAGE_LIMIT", len(buf.getvalue()))
    assert api.post(p + "/materials", headers=auth, files=files).status_code == 413
    assert used(api, auth) == len(buf.getvalue())
    monkeypatch.setattr(service, "STORAGE_LIMIT", 30000000)
    data = success(api.post(p + "/materials", headers=auth, files=files))
    assert data["content"]["segments"] == [{"paragraph": 2, "text": "说明"}]


def test_local_pdf_and_scope(api, writing, monkeypatch):
    from app.modules.parsing import mineru
    from reportlab.pdfgen.canvas import Canvas

    auth, project, _ = writing
    monkeypatch.setattr(mineru, "prepare", lambda: pytest.fail("本地读取不应发起外传"))
    buf = BytesIO()
    canvas = Canvas(buf)
    canvas.showPage()
    canvas.drawString(30, 50, "protocol")
    canvas.save()
    row = success(
        api.post(
            project + "/materials",
            headers=auth,
            files={"file": ("protocol.pdf", buf.getvalue())},
        )
    )
    assert row["content"]["segments"] == [{"page": 2, "text": "protocol"}]
    assert row["content"]["warning"]
    other = signup(api, "u" + uuid4().hex[:10])
    for suffix in ("/file", "/evidence"):
        assert (
            api.get("materials/" + row["id"] + suffix, headers=other).status_code == 404
        )
    path = project + "/manuscripts"
    data = {
        "title": "实证",
        "language": "zh",
        "kind": "empirical",
        "papers": [str(uuid4())],
    }
    assert api.post(path, headers=auth, json=data).status_code == 422


def test_scan_approval_scope(api, writing, monkeypatch):
    from app.modules.parsing import mineru

    auth, project, _ = writing
    monkeypatch.setattr(mineru, "prepare", lambda: pytest.fail("授权范围错误"))
    paths = [
        "materials/"
        + success(
            api.post(
                project + "/materials",
                headers=auth,
                files={"file": (name + ".pdf", pdf(name))},
            )
        )["id"]
        for name in ("a", "b")
    ]
    permit = success(
        api.post(
            paths[0] + "/approval", headers=auth, json={"revision": 1, "consent": True}
        )
    )
    success(api.patch(paths[0], headers=auth, json={"revision": 1, "text": "手动补录"}))
    for path in paths:
        assert (
            api.post(
                path + "/parse", headers=auth, json={**permit, "mode": "mineru"}
            ).status_code
            == 409
        )
