from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_parsing import due, start
from test_stage_one import signup, success


@pytest.fixture
def vectors(api, monkeypatch):
    from app.modules.knowledge import embedding, store

    written = {}
    monkeypatch.setattr(embedding, "embed", lambda texts: [[1, 0] for _ in texts])
    monkeypatch.setattr(store, "ensure", lambda: None)

    def write(owner, version, run, rows, values):
        for seq, text in rows:
            written[f"{run}:{seq}"] = text

    monkeypatch.setattr(store, "write", write)
    monkeypatch.setattr(store, "verify", lambda *args: None)
    monkeypatch.setattr(store, "search", lambda *args: list(written))
    return written


def parse():
    from app.modules.parsing.worker import tick

    assert tick()
    due()
    assert tick()


def search(api, auth):
    return success(api.post("knowledge/search", headers=auth, json={"query": "正文"}))


def test_manual_index(api, paper, vectors, monkeypatch):
    from app.modules.knowledge import store, worker

    auth, create, sent = paper
    path = create("manual").replace("/parse", "/index")
    other = signup(api, "otherindex")
    assert start(api, auth, path).status_code == 409
    assert start(api, other, path, approve=True).status_code == 404
    assert api.get(path, headers=other).status_code == 404
    assert not sent
    key = str(uuid4())
    job = success(start(api, auth, path, key, approve=True))
    assert success(start(api, auth, path, key, approve=True)) == job
    assert success(start(api, auth, path, approve=True))["id"] == job["id"]
    assert not worker.claim()
    parse()
    assert len(sent) == 1
    ticket = worker.claim()
    assert ticket[0] == job["id"] and not worker.claim()
    assert not search(api, auth)["items"]
    worker.execute(*ticket)
    state = success(api.get(path, headers=auth))
    assert state["state"] == "succeeded" and state["written"] == 3
    assert not search(api, other)["items"]
    vectors[str(uuid4()) + ":0"] = "越权数据"
    vectors[job["id"] + ":1"] = "伪造片段"
    hits = search(api, auth)["items"]
    assert [h["text"] for h in hits] == ["摘要", "双栏正文", "无页码"]
    assert hits[1]["page_no"] == 2 and hits[1]["end_char"] == 4
    second = create("other").replace("/parse", "/index")
    assert success(api.get(second, headers=auth))["state"] == "idle"
    assert search(api, auth)["indexed"] == 1
    item = next(
        p
        for p in success(api.get("papers", headers=auth))["items"]
        if p["current_version_id"] == path.split("/")[1]
    )
    success(api.delete("papers/" + item["id"], headers=auth))
    assert not search(api, auth)["items"]
    removed = []
    monkeypatch.setattr(store, "remove", removed.append)
    worker.cleanup()
    assert removed == [job["id"]]


def test_resume_index(api, paper, vectors, monkeypatch):
    from app.modules.knowledge import embedding, store, worker

    auth, create, sent = paper
    original = create("resume")
    success(start(api, auth, original, approve=True))
    parse()
    path = original.replace("/parse", "/index")
    job = success(start(api, auth, path))
    monkeypatch.setattr(embedding, "BATCH", 1)
    calls = []
    write = store.write

    def unreliable(owner, version, run, rows, values):
        calls.append(rows[0][0])
        if len(calls) == 2:
            raise TimeoutError
        write(owner, version, run, rows, values)

    monkeypatch.setattr(store, "write", unreliable)
    worker.execute(*worker.claim())
    failed = success(api.get(path, headers=auth))
    assert failed["state"] == "failed" and failed["written"] == 1
    assert search(api, auth)["indexed"] == 0
    success(
        api.post(
            "jobs/" + job["id"] + "/retry",
            headers=auth,
            json={"attempt": failed["attempt"]},
        )
    )
    worker.execute(*worker.claim())
    assert calls == [0, 1, 1, 2] and len(sent) == 1
    assert search(api, auth)["indexed"] == 1


def test_cancel_index(api, paper, vectors, monkeypatch):
    from app.modules.knowledge import embedding, worker

    auth, create, _ = paper
    path = create("cancel-index").replace("/parse", "/index")
    job = success(start(api, auth, path, approve=True))
    parse()
    ticket = worker.claim()

    def cancel(texts):
        success(
            api.post(
                "jobs/" + job["id"] + "/cancel",
                headers=auth,
                json={"attempt": ticket[1]},
            )
        )
        return [[1, 0] for _ in texts]

    monkeypatch.setattr(embedding, "embed", cancel)
    worker.execute(*ticket)
    assert not vectors and not search(api, auth)["items"]
    assert success(api.get(path, headers=auth))["state"] == "cancelled"


def test_chunks(api):
    from app.modules.knowledge.chunks import chunks

    text = "第一句。" + "长" * 2600
    rows = [
        SimpleNamespace(ordinal=i, section_path=str(i), text=t)
        for i, t in enumerate([text, "下一节"])
    ]
    parts = list(chunks("x", rows))
    assert parts[0].end_char == 4
    assert "".join(text[c.start_char : c.end_char] for c in parts[:-1]) == text
    assert parts[-1].parent > parts[-2].parent > 1
    assert all(c.end_char - c.start_char <= 480 for c in parts)


def test_rank_without_index(api, paper, monkeypatch):
    from app.modules.knowledge import embedding
    from app.modules.search.schema import Hit

    auth, create, _ = paper
    path = create("rank").replace("/parse", "/index")
    hits = [
        Hit(title=t, source="arxiv", source_id=t, abstract="摘要") for t in ["甲", "乙"]
    ]
    owner = success(api.get("papers", headers=auth))["items"][0]
    from app.infrastructure.database.session import Sessions
    from app.modules.paper.model import Paper

    with Sessions() as db:
        uid = db.get(Paper, owner["id"]).owner_id
    for h in hits:
        h.ticket = h.signature(uid)
    payload = {"query": "问题", "items": [h.model_dump() for h in hits]}
    monkeypatch.setattr(
        embedding,
        "embed",
        lambda texts: [[0, 1] if t.startswith("甲") else [1, 0] for t in texts],
    )
    assert success(api.post("search/rank", headers=auth, json=payload))["order"] == [
        1,
        0,
    ]
    assert success(api.get(path, headers=auth))["state"] == "idle"
    assert not success(api.get("jobs", headers=auth))["items"]

    def unavailable(*args):
        raise TimeoutError

    monkeypatch.setattr(embedding, "embed", unavailable)
    assert api.post("search/rank", headers=auth, json=payload).status_code == 503
    payload["items"][0]["title"] = "篡改"
    assert api.post("search/rank", headers=auth, json=payload).status_code == 409


def test_embedding_validation(api, monkeypatch):
    from app.modules.knowledge import embedding as e

    for vectors in ([], [[1]], [[float("nan")] * 1024], [[0] * 1024]):
        monkeypatch.setattr(
            e,
            "request",
            lambda path, body=None, vectors=vectors: {
                "models": [{"name": e.MODEL, "digest": e.DIGEST}],
                "embeddings": vectors,
            },
        )
        with pytest.raises(ValueError):
            e.embed(["测试"])


def test_verification_failure(api, paper, vectors, monkeypatch):
    from app.modules.knowledge import store, worker

    auth, create, sent = paper
    path = create("verify").replace("/parse", "/index")
    job = success(start(api, auth, path, approve=True))
    parse()

    def missing(*args):
        raise store.IncompleteIndex

    monkeypatch.setattr(store, "verify", missing)
    worker.execute(*worker.claim())
    assert not search(api, auth)["items"]
    state = success(api.get(path, headers=auth))
    assert state["state"] == "failed" and state["written"] == 0
    success(
        api.post(
            "jobs/" + job["id"] + "/retry",
            headers=auth,
            json={"attempt": state["attempt"]},
        )
    )
    monkeypatch.setattr(store, "verify", lambda *args: None)
    worker.execute(*worker.claim())
    assert len(vectors) == 3 and len(sent) == 1
    assert search(api, auth)["indexed"] == 1


def test_hybrid_filters(api, monkeypatch):
    from app.modules.knowledge import store

    calls = []

    def search(name, **kwargs):
        calls.append(kwargs)
        ids = ["a", "b"] if kwargs["anns_field"] == "dense" else ["c", "b"]
        field = "child_id" if kwargs["anns_field"] == "dense" else "id"
        return [[{field: key} for key in ids]]

    monkeypatch.setattr(store, "client", lambda: SimpleNamespace(search=search))
    expr = store.scope("owner", ["version"], ["run"])
    assert store.search(expr, [1], "关键词")[0] == "b"
    assert calls[0]["filter"] == calls[1]["filter"] == expr
    assert all(
        field in expr for field in ("model_digest", "owner_id", "version_id", "run_id")
    )


def test_auto_index_ready_only(api, paper, vectors):
    from app.infrastructure.database.session import Sessions
    from app.modules.knowledge import service, worker

    auth, create, sent = paper
    path = create("auto")
    create("unparsed")
    with Sessions() as db:
        assert not service.enqueue_ready(db)
    assert not sent
    success(start(api, auth, path, approve=True))
    parse()
    with Sessions() as db:
        job = service.enqueue_ready(db)
        assert job["completed"] == 1
        assert not service.enqueue_ready(db)
    worker.execute(*worker.claim())
    assert search(api, auth)["indexed"] == 1
    assert len(sent) == 1
