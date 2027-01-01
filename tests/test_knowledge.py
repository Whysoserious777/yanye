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

    def search(*args, **kwargs):
        return [[{"child_id": key} for key in written]]

    monkeypatch.setattr(store, "client", lambda: SimpleNamespace(search=search))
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
    parts = list(chunks("x", rows, "section-2000-480-v1"))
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
    # 同一隔离库内的其他测试可能留下可索引论文，先让模拟执行器处理完它们。
    with Sessions() as db:
        while service.enqueue_ready(db):
            worker.execute(*worker.claim())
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


def test_retrieval_ask(api, paper, vectors, monkeypatch):
    import json

    from app.modules.knowledge import embedding, store, worker
    from test_reading import setup_model

    auth, create, _ = paper
    path = create("rag")
    url = path.replace("/parse", "/ask")
    reply = {"answer": "结论[1][999]", "used": [1, 999], "sufficient": True}
    key, pid, calls = setup_model(api, auth, monkeypatch, lambda _: json.dumps(reply))
    data = {
        "mode": "retrieval",
        "profile_id": pid,
        "revision": 1,
        "question": "实验结果？",
    }

    def ask():
        return api.post(url, headers=key, json=data)

    before = len(calls)
    assert ask().json()["code"] == "PARSE_REQUIRED"
    success(start(api, auth, path, approve=True))
    parse()
    assert ask().json()["code"] == "INDEX_PENDING"
    assert len(calls) == before
    job = success(start(api, auth, path.replace("/parse", "/index")))
    worker.execute(*worker.claim())
    other = create("different").replace("/parse", "/index")
    other_job = success(start(api, auth, other, approve=True))
    parse()
    worker.execute(*worker.claim())
    broken = set()
    hits = [other_job["id"] + ":0", job["id"] + ":1"]

    def search(name, **kwargs):
        assert path.split("/")[1] in kwargs["filter"]
        assert other.split("/")[1] not in kwargs["filter"]
        if kwargs["anns_field"] in broken:
            raise OSError
        return [[{"child_id": item} for item in hits]]

    monkeypatch.setattr(store, "client", lambda: SimpleNamespace(search=search))
    result = success(ask())
    assert result["retrieval"] == "hybrid"
    assert len(calls) == before + 1
    pieces = json.loads(calls[-1].split("\n")[-1])["evidence"]
    assert "双栏正文" in [piece["text"] for piece in pieces]
    assert pieces[0]["text"] == "双栏正文"
    assert len(pieces) == len({piece["text"] for piece in pieces})
    assert result["answer"] == "结论[1]〔待补证据〕"
    assert result["evidence"][0]["quote"] == pieces[0]["text"]
    broken.add("sparse")
    reply.update(answer="猜测[999]", used=[999])
    result = success(ask())
    assert result["retrieval"] == "dense"
    assert not result["sufficient"] and not result["evidence"]
    broken.clear()

    def offline(_):
        raise OSError

    monkeypatch.setattr(embedding, "embed", offline)
    reply.update(answer="无依据[1]", sufficient=False)
    result = success(ask())
    assert result["retrieval"] == "sparse" and not result["sufficient"]
    hits.pop()
    before = len(calls)
    assert not success(ask())["sufficient"]
    broken.add("sparse")
    assert ask().status_code == 503
    assert len(calls) == before


def test_retrieval_offsets_and_context(api, paper, vectors, monkeypatch):
    import json

    from app.infrastructure.database.session import Sessions
    from app.modules.knowledge import store, worker
    from app.modules.parsing.model import Paragraph, Run
    from test_reading import setup_model

    auth, create, _ = paper
    path = create("offsets")
    job = success(start(api, auth, path.replace("/parse", "/index"), approve=True))
    parse()
    with Sessions.begin() as db:
        row = (
            db.query(Paragraph)
            .join(Run, Run.id == Paragraph.parse_id)
            .filter(Run.version_id == path.split("/")[1], Paragraph.page_no == 2)
            .one()
        )
        row.section_path = "结果"
        row.text = "前" * 480 + "中" * 480 + "后" * 960 + "远" * 480
    worker.execute(*worker.claim())

    def search(*args, **kwargs):
        return [[{"id": job["id"] + ":2"}]]

    monkeypatch.setattr(store, "client", lambda: SimpleNamespace(search=search))
    key, pid, calls = setup_model(api, auth, monkeypatch, '{"answer":"结果[1]"}')
    result = success(
        api.post(
            path.replace("/parse", "/ask"),
            headers=key,
            json={
                "mode": "retrieval",
                "question": "结果",
                "revision": 1,
                "profile_id": pid,
            },
        )
    )
    rows = json.loads(calls[-1].split("\n")[-1])["evidence"]
    assert rows[0]["text"] == "中" * 480
    assert "前" in calls[-1] and "后" in calls[-1] and "远" not in calls[-1]
    evidence = result["evidence"][0]
    assert evidence["page_no"] == 2 and evidence["quote"] == "中" * 480
    assert (evidence["start_char"], evidence["end_char"]) == (480, 960)


@pytest.mark.parametrize("legacy", [True, False])
def test_writing_parent_sources(api, paper, vectors, monkeypatch, legacy):
    from app.infrastructure.database.session import Sessions
    from app.modules.knowledge import repository, store, worker
    from app.modules.knowledge.chunks import LEGACY, STRATEGY
    from app.modules.knowledge.model import IndexRun
    from app.modules.manuscript import chat_sources, lexical
    from app.modules.paper.model import CurrentVersion, Paper
    from app.modules.parsing.model import Paragraph, Run

    auth, create, _ = paper
    path = create("parents")
    version = path.split("/")[1]
    job = success(start(api, auth, path.replace("/parse", "/index"), approve=True))[
        "id"
    ]
    parse()
    text = "甲" * 480 + "乙" * 480 + "丙" * 480 + "末尾条件" * 27
    with Sessions.begin() as db:
        run = db.get(IndexRun, job)
        assert run.strategy == STRATEGY
        if legacy:
            run.strategy = LEGACY
        rows = (
            db.query(Paragraph)
            .join(Run, Run.id == Paragraph.parse_id)
            .filter(Run.version_id == version)
            .order_by(Paragraph.ordinal)
            .all()
        )
        rows[0].section_path = rows[1].section_path = "实验"
        rows[0].page_no = 1
        rows[1].text = text
        rows[2].section_path = "结论"
        p = (
            db.query(Paper)
            .join(CurrentVersion, CurrentVersion.paper_id == Paper.id)
            .filter(CurrentVersion.version_id == version)
            .one()
        )
        p.authors = "作者甲"
        p.year = 2025
        p.doi = "10.1234/example"
        draft = SimpleNamespace(owner_id=p.owner_id, papers=[p.id])
        title = p.title
    worker.execute(*worker.claim())
    with Sessions() as db:
        assert repository.next_ready(db) is None
        chosen = [job + ":4", job + ":3"]
        monkeypatch.setattr(store, "search", lambda *args, **kw: chosen)
        keys, hits = chat_sources.passages(db, draft, "实验", None)
        assert keys == chosen[:1] and len(hits) == 1
        h = hits[0]
        assert h["text"] == "摘要\n" + text
        assert h["pages"] == [1, 2] and h["page"] == 2 and h["section"] == "实验"
        assert (h["title"], h["year"], h["doi"], h["authors"]) == (
            title,
            2025,
            "10.1234/example",
            "作者甲",
        )
        assert chat_sources.passages(db, draft, "实验", keys) == (keys, hits)
        pieces = repository.context(db, draft.owner_id, version, job, chosen)
        assert (
            "".join(
                p.text[a:b]
                for p, a, b in sorted(pieces, key=lambda t: (t[0].ordinal, t[1]))
            )
            == "摘要" + text
        )
        raw = lexical.search(db, {version}, "末尾条件")
        _, fallback = chat_sources.passages(db, draft, "末尾条件", [raw[0][1]])
        assert fallback[0]["text"] == text and fallback[0]["title"] == title


def test_writing_large_retrieval(api, paper, vectors, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.knowledge import store, worker
    from app.modules.knowledge.model import Chunk
    from app.modules.manuscript import chat_sources
    from app.modules.paper.model import CurrentVersion
    from app.modules.parsing.model import Paragraph, Run

    auth, create, _ = paper
    path = create("wide")
    version = path.split("/")[1]
    job = success(start(api, auth, path.replace("/parse", "/index"), approve=True))[
        "id"
    ]
    parse()
    with Sessions.begin() as db:
        run = db.query(Run).filter_by(version_id=version).one()
        current = db.query(CurrentVersion).filter_by(version_id=version).one()
        draft = SimpleNamespace(owner_id=current.owner_id, papers=[current.paper_id])
        for i in range(55):
            db.add(
                Paragraph(
                    parse_id=run.id,
                    ordinal=100 + i,
                    page_no=i + 1,
                    section_path=f"背景{i}",
                    text=f"研究现状{i}" + "文" * 1500,
                )
            )
    worker.execute(*worker.claim())
    with Sessions() as db:
        keys = [
            f"{job}:{c.seq}"
            for c in db.query(Chunk).filter_by(run_id=job).order_by(Chunk.seq)
        ]

        def search(*args, limit, **kwargs):
            return keys[:limit]

        monkeypatch.setattr(store, "search", search)
        for cap in (10, 20, 50):
            _, hits = chat_sources.passages(
                db, draft, "研究现状", None, chapter_limit=cap
            )
            assert len({h["parent_id"] for h in hits}) == cap
            assert all(h["_match"] in h["text"] for h in hits)
        monkeypatch.setattr(store, "search", lambda *args, **kwargs: [])
        keys, hits = chat_sources.passages(
            db, draft, "研究现状", None, chapter_limit=50
        )
        assert len(hits) == 50 and all(k.startswith("raw-") for k in keys)


def test_balanced_tail_and_budget(api):
    from app.modules.knowledge.chunks import LEGACY, split
    from app.modules.manuscript.parent_sources import cost, select_hits

    text = "甲" * 1550
    assert list(split(text, strategy=LEGACY))[-1] == (1440, 1550)
    parts = list(split(text))
    assert parts[-2][1] - parts[-1][0] == 64
    assert all(240 <= b - a <= 480 for a, b in parts)
    rows = [{"parent_id": str(i), "text": "字" * 1500} for i in range(8)]
    keys, hits = select_hits(list(range(8)), rows, initial=True)
    assert keys == [0, 1] and sum(map(cost, hits)) <= 4000
    assert (
        len(
            select_hits(
                list(range(8)), [dict(r, text="短") for r in rows], initial=True
            )[1]
        )
        == 5
    )
