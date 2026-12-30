from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from test_stage_one import signup, success


def create(api, auth, scenario="success", key=None):
    return api.post(
        "jobs",
        json={"kind": "mock", "scenario": scenario},
        headers={**auth, "Idempotency-Key": key or str(uuid4())},
    )


def act(api, auth, path, action, attempt=1, risk=False):
    return api.post(
        path + "/" + action,
        json={"attempt": attempt, "confirm_risk": risk},
        headers=auth,
    )


def test_owner(api):
    first = signup(api, "taskfirst")
    second = signup(api, "tasksecond")
    key = str(uuid4())
    job = success(create(api, first, key=key))
    assert success(create(api, first, key=key))["id"] == job["id"]
    assert create(api, first, "fail", key).status_code == 409
    path = "jobs/" + job["id"]
    assert api.get(path, headers=second).status_code == 404
    assert success(api.get("jobs", headers=second))["items"] == []
    for action in ["cancel", "read", "retry", "continue"]:
        assert act(api, second, path, action, 0).status_code == 404
    assert success(act(api, first, path, "cancel", 0))["state"] == "cancelled"
    assert (
        api.post(
            "jobs",
            json={"kind": "mock", "key": "no-secrets"},
            headers={**first, "Idempotency-Key": str(uuid4())},
        ).status_code
        == 422
    )


def test_claim_and_cancel(api):
    from app.workers.executor import claim, execute, finish

    auth = signup(api, "taskrace")
    job = success(create(api, auth))
    path = "jobs/" + job["id"]
    gate = Barrier(2)

    def pick():
        gate.wait()
        return claim()

    with ThreadPoolExecutor(2) as pool:
        tickets = list(pool.map(lambda _: pick(), range(2)))
    assert tickets.count(None) == 1 and (job["id"], 1) in tickets
    seen = []

    def step(scenario, attempt, index):
        seen.append(index)
        if index == 1:
            success(act(api, auth, path, "cancel"))

    execute(job["id"], 1, step)
    assert seen == [0, 1]
    assert not finish(job["id"], 1, 1, None)
    data = success(api.get(path, headers=auth))
    assert data["state"] == "cancelled" and data["completed"] == 1
    assert data["steps"][0]["output_ref"] and not data["unread"]


@pytest.mark.parametrize(
    "scenario", ["confirm", "fail", "unknown", "interrupt", "cancel"]
)
def test_resume(api, scenario, monkeypatch):
    from app.infrastructure.database.session import Sessions
    from app.modules.task.model import Job
    from app.workers import executor as worker

    auth = signup(api, "job" + scenario)
    job = success(
        create(
            api,
            auth,
            {"interrupt": "success", "cancel": "confirm"}.get(scenario, scenario),
        )
    )
    path = "jobs/" + job["id"]
    seen = []
    monkeypatch.setattr(worker.time, "sleep", lambda _: None)

    def step(kind, attempt, index):
        seen.append(index)
        if scenario == "interrupt" and attempt == 1 and index == 1:
            with Sessions() as db:
                db.get(Job, job["id"]).lease_until = worker.now() - worker.timedelta(
                    seconds=1
                )
                db.commit()
        return worker.simulate(kind, attempt, index)

    worker.execute(*worker.claim(), step)
    assert worker.claim() is None
    data = success(api.get(path, headers=auth))
    assert data["completed"] == 1 and data["unread"]
    assert success(api.get("jobs", headers=auth))["unread_count"] == 1
    success(act(api, auth, path, "read"))
    assert success(api.get("jobs", headers=auth))["unread_count"] == 0
    if scenario == "cancel":
        success(act(api, auth, path, "cancel"))
        assert act(api, auth, path, "continue").status_code == 409
        return
    if scenario in ("unknown", "interrupt"):
        assert data["risk"] and act(api, auth, path, "retry").status_code == 409
    assert worker.claim() is None and seen == [0, 1]
    action = "continue" if scenario == "confirm" else "retry"
    success(act(api, auth, path, action, risk=True))
    assert act(api, auth, path, action, risk=True).status_code == 409
    worker.execute(*worker.claim(), step)
    assert seen == [0, 1, 1, 2]
    data = success(api.get(path, headers=auth))
    assert data["state"] == "succeeded" and data["completed"] == 3
    assert all(s["state"] == "succeeded" for s in data["steps"])
    assert success(api.get("jobs", headers=auth))["items"][0]["completed"] == 3
