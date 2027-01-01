from io import BytesIO
from uuid import uuid4

from PIL import Image
from test_reading import setup_model
from test_stage_one import signup, success


def test_editor(api, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.manuscript import editor
    from app.modules.manuscript.model import Manuscript
    from app.modules.paper.model import Paper
    from app.modules.project.model import ProjectPaper

    auth = signup(api, "e" + uuid4().hex[:10])
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "课题"}))["id"]
    )
    path = (
        "manuscripts/"
        + success(
            api.post(
                project + "/manuscripts",
                headers=auth,
                json={"title": "论文", "language": "zh", "kind": "empirical"},
            )
        )["id"]
    )
    with Sessions.begin() as db:
        draft = db.get(Manuscript, path.split("/")[-1])
        papers = [
            Paper(owner_id=draft.owner_id, title=t, authors="作者", year=2020)
            for t in ("甲", "乙", "丙")
        ]
        db.add_all(papers)
        db.flush()
        ids = [p.id for p in papers]
        db.add(
            ProjectPaper(
                owner_id=draft.owner_id, project_id=draft.project_id, paper_id=ids[0]
            )
        )
        draft.papers = ids[:2]
        draft.doc_json = [{"title": "第一章", "text": "旧稿", "evidence": []}]
    img = BytesIO()
    Image.new("RGB", (20, 20)).save(img, "PNG")
    pic = success(
        api.post(
            project + "/materials",
            headers=auth,
            data={"name": "插图"},
            files={"file": ("test.png", img.getvalue(), "image/png")},
        )
    )["id"]

    def respond(prompt):
        assert "手动" in prompt
        return '{"paragraphs":["新稿[1]"]}'

    key, _, calls = setup_model(api, auth, monkeypatch, respond)

    def headers(n):
        return {**key, "If-Match": str(n)}

    url = path + "/chapters/1"
    data = {
        "title": "第一章",
        "nodes": [
            {"kind": "h2", "text": "第二级"},
            {"kind": "paragraph", "text": "手动[2][1][2]"},
            {"kind": "formula", "text": "x=1"},
            {"kind": "table", "rows": [["量"], ["0"]]},
            {"kind": "figure", "material": pic, "text": "示意图"},
        ],
        "sources": ids[:2],
    }
    assert success(api.put(url, headers=headers(1), json=data))["version"] == 2
    assert success(api.get(path + "/revisions", headers=auth)) == []
    named = success(
        api.post(path + "/revisions", headers=headers(2), json={"name": "初版"})
    )
    for fmt, signature in [
        ("docx", b"PK"),
        ("latex", b"PK"),
        ("pdf", b"%PDF"),
        ("md", b"#"),
    ]:
        r = api.post(path + "/export", headers=headers(2), json={"format": fmt})
        assert r.content.startswith(signature), r.content[:200]
    text = r.content.decode()
    assert "手动[1][2][1]" in text and text.index("乙") < text.index("甲")
    assert "示意图" in text and "x=1" in text

    def candidate(v):
        payload = {"instruction": "精简"}
        p = success(api.post(url + "/preview", headers=headers(v), json=payload))
        return success(
            api.post(
                url + "/regenerate",
                headers=headers(v),
                json=dict(payload, confirmed=True, preview_id=p["preview_id"]),
            )
        )

    first = candidate(2)
    assert len(success(api.get(path + "/revisions", headers=auth))) == 2
    success(api.put(url, headers=headers(2), json=data))

    def apply(v, r):
        return api.post(
            url + "/apply",
            headers=headers(v),
            json={"confirmed": True, "preview_id": r["id"]},
        )

    assert apply(3, first).status_code == 409
    assert success(api.get(path + "/revisions/" + first["id"], headers=auth))[
        "candidate"
    ]["text"].startswith("第二级")
    second = candidate(3)
    from sqlalchemy.exc import SQLAlchemyError

    def broken_backup(*args):
        raise SQLAlchemyError("模拟备份写入失败")

    with monkeypatch.context() as patch:
        patch.setattr(editor, "record", broken_backup)
        assert apply(3, second).status_code == 503
        assert "手动" in success(api.get(path, headers=auth))["blocks"][0]["text"]
    assert api.put(url, headers=headers(2), json=data).status_code == 409
    assert success(apply(3, second))["version"] == 4
    assert "新稿" in success(api.get(path, headers=auth))["blocks"][0]["text"]
    old = api.post(
        path + "/export",
        headers=auth,
        json={"revision_id": named["id"], "format": "md"},
    )
    assert old.content == r.content and len(calls) == 3  # 含模型配置连通性测试
    backup = next(
        r
        for r in success(api.get(path + "/revisions", headers=auth))
        if r["kind"] == "backup"
    )
    restore = "revisions/" + backup["id"] + "/restore"
    with monkeypatch.context() as patch:
        patch.setattr(editor, "record", broken_backup)
        assert (
            api.post(restore, headers=headers(4), json={"confirmed": True}).status_code
            == 503
        )
        assert "新稿" in success(api.get(path, headers=auth))["blocks"][0]["text"]
    assert (
        api.post(restore, headers=headers(4), json={"confirmed": False}).status_code
        == 422
    )
    assert (
        success(api.post(restore, headers=headers(4), json={"confirmed": True}))[
            "version"
        ]
        == 5
    )
    assert (
        api.post(path + "/export", headers=headers(5), json={"format": "md"}).content
        == old.content
    )
    assert (
        len(
            [
                r
                for r in success(api.get(path + "/revisions", headers=auth))
                if r["kind"] == "backup"
            ]
        )
        == 2
    )
    other = signup(api, "e" + uuid4().hex[:10])
    assert api.get(path + "/revisions", headers=other).status_code == 404

    def passages(db, draft, *args):
        return [], [
            {"paper": draft.papers.index(ids[2]) + 1, "text": "证据内容"}
        ] if ids[2] in draft.papers else []

    monkeypatch.setattr(editor.chat_sources, "passages", passages)

    def lookup(**options):
        return success(
            api.post(
                path + "/citations/suggest",
                headers=auth,
                json=dict(sentence="证据", **options),
            )
        )["items"]

    assert lookup() == [] and lookup(scope="library")[0]["id"] == ids[2]
