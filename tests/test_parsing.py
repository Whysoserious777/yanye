from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from test_stage_one import pdf, signup, success


def start(api, auth, path, key=None, **body):
    return api.post(
        path, headers={**auth, "Idempotency-Key": key or str(uuid4())}, json=body
    )


def due():
    from app.infrastructure.database.base import now
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Run

    with Sessions.begin() as db:
        db.query(Run).filter_by(state="polling").update({"next_poll_at": now()})


def test_shared_parse(api, paper):
    from app.modules.parsing.worker import tick

    auth, create, sent = paper
    path = create("first")
    assert start(api, auth, path).status_code == 409
    assert start(api, auth, path, approve="true").status_code == 422
    assert not tick() and not sent
    other = signup(api, "parseother")
    assert api.get(path, headers=other).status_code == 404
    assert start(api, other, path, approve=True).status_code == 404
    key = str(uuid4())

    def submit(k):
        return success(start(api, auth, path, k, approve=True))["id"]

    with ThreadPoolExecutor(2) as pool:
        a, b = pool.map(submit, [key, str(uuid4())])
    assert a != b and submit(key) == a
    assert (
        success(api.get("papers", headers=auth))["items"][0]["parse_state"] == "queued"
    )
    success(api.post(f"jobs/{a}/cancel", headers=auth, json={"attempt": 0}))
    from app.infrastructure.database.session import engine

    if engine.dialect.name == "postgresql":
        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(lambda _: tick(), range(2))) == [False, True]
    else:
        assert tick()
    assert sent == [pdf("first")]
    due()
    assert tick()
    result = success(api.get(path, headers=auth))
    brief = success(api.get(path + "?status_only=true", headers=auth))
    assert (
        success(api.get("papers", headers=auth))["items"][0]["parse_state"] == "ready"
    )
    assert brief["state"] == "ready" and brief["items"] == []
    assert [p["page_no"] for p in result["items"]] == [1, 2, None]
    assert result["items"][1]["section_path"] == "摘要"
    assert success(api.get(f"jobs/{a}", headers=auth))["state"] == "cancelled"
    assert success(api.get(f"jobs/{b}", headers=auth))["state"] == "succeeded"
    assert success(start(api, auth, path))["state"] == "ready"
    assert not tick() and len(sent) == 1


def test_delete_parsed(api, paper):
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Paragraph, Run, Waiter
    from app.modules.parsing.worker import tick
    from app.modules.task.model import Job, Step

    auth, create, _ = paper
    path = create("parsed-delete")
    job = success(start(api, auth, path, approve=True))["id"]
    assert tick()
    due()
    assert tick()
    assert success(api.get(path, headers=auth))["items"]
    with Sessions() as db:
        rid = db.get(Waiter, job).parse_id
    item = success(api.get("papers", headers=auth))["items"][0]
    success(api.delete("papers/" + item["id"], headers=auth))
    assert api.get(path, headers=auth).status_code == 404
    assert api.get(path.replace("/parse", "/file"), headers=auth).status_code == 404
    with Sessions() as db:
        assert db.get(Run, rid) is None and db.get(Job, job) is None
        assert db.get(Waiter, job) is None
        assert db.query(Paragraph).filter_by(parse_id=rid).count() == 0
        assert db.query(Step).filter_by(job_id=job).count() == 0


def test_cancel_and_revoke(api, paper, monkeypatch):
    from app.modules.parsing import mineru, worker

    auth, create, sent = paper
    one = create("a")
    job = success(start(api, auth, one, approve=True, remember=True))

    def cancel():
        success(
            api.post("jobs/" + job["id"] + "/cancel", headers=auth, json={"attempt": 1})
        )
        return "id", "fake"

    monkeypatch.setattr(mineru, "prepare", cancel)
    worker.tick()
    assert not sent and success(api.get(one, headers=auth))["state"] == "cancelled"
    two = create("b")
    success(start(api, auth, two))
    success(api.post("me/mineru/revoke", headers=auth))
    worker.tick()
    assert not sent and start(api, auth, two).status_code == 409


def test_revoked_before_first_upload(api, paper):
    from app.modules.parsing.worker import tick

    auth, create, sent = paper
    path = create("revoke")
    job = success(start(api, auth, path, approve=True, remember=True))
    success(api.post("me/mineru/revoke", headers=auth))
    tick()
    assert not sent
    assert (
        success(api.get("jobs/" + job["id"], headers=auth))["error_code"]
        == "CONSENT_REVOKED"
    )


def test_invalid_service_addresses(api):
    from app.modules.parsing import mineru

    with pytest.raises(mineru.Problem, match="INVALID_ENDPOINT"):
        mineru.transfer("PUT", "https://example.com/upload", b"test")
    with pytest.raises(mineru.Problem, match="INVALID_ENDPOINT"):
        mineru.transfer("GET", "https://example.com/result", api=True)


def test_uncertain_upload(api, paper, monkeypatch):
    from app.modules.parsing import mineru, worker

    auth, create, sent = paper
    path = create("timeout")
    success(start(api, auth, path, approve=True))

    def timeout(url, body):
        sent.append(body)
        raise TimeoutError

    monkeypatch.setattr(mineru, "upload", timeout)
    worker.tick()
    assert start(api, auth, path, approve=True).status_code == 409
    success(start(api, auth, path, approve=True, confirm_risk=True))
    worker.tick()
    assert len(sent) == 1 and success(api.get(path, headers=auth))["state"] == "ready"
