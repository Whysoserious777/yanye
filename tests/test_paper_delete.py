from uuid import uuid4

from test_stage_one import pdf, signup, success, upload, used


def disk_file(paper):
    from app.infrastructure.database.session import Sessions
    from app.infrastructure.storage import pdf_path
    from app.modules.paper.model import PaperVersion
    from app.modules.storage.model import FileObject

    with Sessions() as db:
        version = db.get(PaperVersion, paper["current_version_id"])
        return pdf_path(db.get(FileObject, version.file_id))


def test_shared_pdf_and_isolation(api):
    owner = signup(api, "deleteowner")
    other = signup(api, "deleteother")
    content = pdf("shared")
    first = success(upload(api, owner, content))
    duplicate = success(
        api.post(
            "papers",
            headers=owner,
            data={"source": "example", "source_id": "123"},
            files={"file": ("doc.pdf", content)},
        )
    )
    assert duplicate["id"] != first["id"]
    path = disk_file(first)
    assert path == disk_file(duplicate)
    project = success(api.post("projects", headers=owner, json={"title": "课题"}))
    linked = f"projects/{project['id']}/papers"
    assert api.put(linked + "/" + duplicate["id"], headers=owner).is_success
    url = "papers/" + duplicate["id"]
    assert api.delete(url, headers=other).status_code == 404
    assert api.delete(url).status_code == 401
    assert success(api.get(linked, headers=owner))["items"]
    assert not success(api.delete(url, headers=owner))["cleanup_pending"]
    assert not success(api.get(linked, headers=owner))["items"]
    assert api.delete(url, headers=owner).status_code == 404
    assert path.read_bytes() == content and used(api, owner) == len(content)
    success(api.delete("papers/" + first["id"], headers=owner))
    assert not path.exists() and used(api, owner) == 0
    record = success(api.post("papers", headers=owner, json={"title": "无全文"}))
    success(api.delete("papers/" + record["id"], headers=owner))
    assert not success(api.get("papers", headers=owner))["items"]


def test_delete_during_poll(api, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing import mineru, worker
    from app.modules.parsing.model import Run

    owner = signup(api, "deletepoll")
    paper = success(upload(api, owner, pdf("pending")))
    route = "papers/" + paper["id"]
    path = "versions/" + paper["current_version_id"] + "/parse"
    job = success(
        api.post(
            path,
            headers={**owner, "Idempotency-Key": str(uuid4())},
            json={"approve": True},
        )
    )
    monkeypatch.setattr(mineru, "prepare", lambda: ("batch", "mock"))
    monkeypatch.setattr(mineru, "upload", lambda *args: None)
    assert worker.tick()
    from test_parsing import due

    due()

    def poll(batch):
        assert batch == "batch"
        success(api.delete(route, headers=owner))
        return [{"ordinal": 1, "text": "late result"}]

    monkeypatch.setattr(mineru, "poll", poll)
    assert worker.tick()
    with Sessions() as db:
        assert (
            db.query(Run).filter_by(version_id=paper["current_version_id"]).first()
            is None
        )
    assert api.get("jobs/" + job["id"], headers=owner).status_code == 404


def test_file_retry(api, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.storage import service

    owner = signup(api, "deletebusy")
    paper = success(upload(api, owner, pdf("busy")))
    path = disk_file(paper)

    def busy(*args):
        raise PermissionError()

    with monkeypatch.context() as patch:
        patch.setattr(service, "remove_pdf", busy)
        assert success(api.delete("papers/" + paper["id"], headers=owner))[
            "cleanup_pending"
        ]
    assert path.exists()
    with Sessions() as db:
        assert service.cleanup(db, [path.parent.name + "/" + path.name])
    assert not path.exists()
