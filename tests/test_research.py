import json

from test_parsing import due
from test_reading import setup_model
from test_stage_one import signup, success


def test_research(api, paper, monkeypatch):
    from app.modules.parsing.worker import tick
    from app.modules.research import worker
    from app.modules.search import service

    auth, create, sent = paper
    queue = []
    monkeypatch.setattr(
        worker.pool, "submit", lambda fn, *args: queue.append(lambda: fn(*args))
    )
    summaries = []

    def answer(prompt):
        if "撰写可编辑大纲" in prompt:
            return '{"chapters":[{"title":"引言","focus":"研究问题"},{"title":"方法","focus":"验证假设"}]}'
        if "逐维度" in prompt:
            return '{"items":[{"dimension":"方法","value":"方法一","ref":1}]}'
        if "综合对比" in prompt:
            summaries.append(prompt)
            return (
                "{}"
                if len(summaries) == 1
                else '{"conclusions":[{"text":"共同点","refs":[1,2]}]}'
            )
        if "三个待验证" in prompt:
            return json.dumps(
                {
                    "ideas": [
                        {
                            "hypothesis": h,
                            "difference": "差异",
                            "experiment": "方案",
                            "metrics": "指标",
                            "risk": "风险",
                            "query": h,
                            "refs": [1],
                        }
                        for h in ["A", "B", "C"]
                    ]
                }
            )
        return '{"text":"评估结果"}'

    key, _, calls = setup_model(api, auth, monkeypatch, answer)
    project = success(api.post("projects", headers=auth, json={"title": "对比研究"}))[
        "id"
    ]
    versions = [create("research" + str(i)).split("/")[1] for i in range(2)]
    for p in success(api.get("papers", headers=auth))["items"]:
        success(api.put(f"projects/{project}/papers/" + p["id"], headers=auth))

    def run(kind, **args):
        body = dict(kind=kind, project_id=project, **args)
        preview = success(api.post("research/preview", headers=auth, json=body))
        body.update(
            preview_id=preview["preview_id"],
            confirmed=True,
            approve=True,
            confirm_risk=True,
        )
        free = kind in ("refine", "resume")
        if free:
            assert preview["estimated_tokens"] == preview["calls"] == 0
            body["confirmed"] = False
        if kind in ("critique", "revision"):
            assert (
                preview["calls"] == 1
                and preview["estimated_tokens"] == preview["input_tokens"] + 4096
            )
            estimates.append(preview["input_tokens"])
            assert (
                api.post(
                    "research", headers=key, json=dict(body, confirmed=False)
                ).status_code
                == 409
            )
        return success(api.post("research", headers=auth if free else key, json=body))[
            "id"
        ]

    def history():
        return success(api.get(f"projects/{project}/research", headers=auth))

    jid = run(
        "compare", versions=versions, question="研究什么", dimensions=["方法", "成本"]
    )
    assert tick() and tick()
    due()
    assert tick() and tick()
    queue.pop()()
    assert history()[0]["state"] == "failed"
    assert history()[0]["result"]["summary_error"]
    run("summary", source=jid)
    queue.pop()()
    assert history()[0]["state"] == "succeeded"
    assert (
        len(sent) == 2
        and len(summaries) == 2
        and sum("逐维度" in x for x in calls) == 2
    )
    assert history()[0]["result"]["papers"][0]["cells"]["成本"] == []
    queries = []

    def lookup(data):
        queries.append(data["query"])
        return {
            "request_id": "test",
            "statuses": [
                {"source": "arxiv", "status": "failed" if len(queries) == 1 else "ok"}
            ],
            "items": [],
        }

    monkeypatch.setattr(service, "agent_search", lookup)
    run("ideas", source=jid)
    assert not queries
    idea = history()[0]["result"]["ideas"][1]
    estimates = []
    before = len(calls)
    rid = run("refine", source=jid, idea_id=idea["id"], proposal="方案B", query="B")
    queue.pop()()
    assert history()[0]["state"] == "failed" and queries == ["B"]
    run("resume", source=rid)
    queue.pop()()
    assert history()[0]["state"] == "waiting" and len(calls) == before
    assert (
        api.post(
            "research/preview",
            headers=auth,
            json={"project_id": project, "kind": "revision", "source": rid},
        ).status_code
        == 409
    )
    run("critique", source=rid)
    queue.pop()()
    assert history()[0]["state"] == "waiting" and len(calls) == before + 1
    assert "revision" not in history()[0]["result"]
    run("revision", source=rid)
    queue.pop()()
    from app.modules.reading.prompts import estimate

    assert len(calls) == before + 2 and estimates == [
        estimate(p) for p in calls[before:]
    ]
    assert history()[0]["state"] == "succeeded" and queries == ["B", "B"]
    assert sum("根据质疑修订一次" in x for x in calls) == 1
    assert history()[0]["result"]["proposal"] == "方案B"
    success(api.put(f"ideas/{rid}/choice", headers=auth, json={"version": "original"}))
    choices = success(api.get(f"projects/{project}/writing-results", headers=auth))
    assert {jid, rid, idea["id"]} <= {item["id"] for item in choices}
    assert next(item["text"] for item in choices if item["id"] == rid) == "方案B"
    body = {"title": "写作", "kind": "empirical", "language": "zh", "research": [rid]}
    draft = success(
        api.post(f"projects/{project}/manuscripts", headers=auth, json=body)
    )
    assert draft["research"] == [rid]
    assert next(i["role"] for i in choices if i["id"] == jid) == "comparison"
    assert next(i["role"] for i in choices if i["id"] == rid) == "direction"
    url = f"projects/{project}/manuscripts"
    duplicate = {**body, "research": [rid, idea["id"]]}
    assert api.post(url, headers=auth, json=duplicate).status_code == 422
    combined = {**body, "research": [rid, jid]}
    combined_draft = success(api.post(url, headers=auth, json=combined))
    assert combined_draft["research"] == [rid, jid]
    preview = "manuscripts/" + draft["id"] + "/outline/preview"
    headers = {**auth, "If-Match": "1"}
    for item, expected in [(draft, []), (combined_draft, ["共同点"])]:
        endpoint = "manuscripts/" + item["id"] + "/outline"
        token = success(api.post(endpoint + "/preview", headers=headers))
        payload = {"preview_id": token["preview_id"], "confirmed": True}
        success(api.post(endpoint, headers={**key, "If-Match": "1"}, json=payload))
        context = json.loads(calls[-1].split("\n")[-1])
        assert context["direction"]["text"] == "方案B"
        assert [c["text"] for c in context["comparisons"]] == expected
    headers["If-Match"] = "2"
    success(api.post(preview, headers=headers))
    success(api.put(f"ideas/{rid}/choice", headers=auth, json={"version": "revision"}))
    assert api.post(preview, headers=headers).status_code == 409
    success(api.put(f"ideas/{rid}/choice", headers=auth, json={"version": "original"}))
    another = success(api.post("projects", headers=auth, json={"title": "其他"}))["id"]
    assert (
        api.post(f"projects/{another}/manuscripts", headers=auth, json=body).status_code
        == 422
    )
    other = signup(api, "researchother")
    assert api.get(f"projects/{project}/research", headers=other).status_code == 404


def test_limits_cancel_and_partial(api, paper, monkeypatch):
    from app.infrastructure.database.base import now
    from app.infrastructure.database.session import Sessions
    from app.modules.parsing.model import Run
    from app.modules.parsing.worker import tick
    from app.modules.research import worker
    from app.modules.research.repository import recover
    from app.modules.task.model import Job

    auth, create, sent = paper
    queue = []
    monkeypatch.setattr(
        worker.pool, "submit", lambda fn, *args: queue.append(lambda: fn(*args))
    )
    key, _, calls = setup_model(
        api,
        auth,
        monkeypatch,
        lambda prompt: (
            '{"items":[{"dimension":"方法","value":"第一段","ref":1}]}'
            if "逐维度" in prompt
            else '{"conclusions":[{"text":"结论","refs":[1,2]}]}'
        ),
    )
    project = success(api.post("projects", headers=auth, json={"title": "边界验证"}))[
        "id"
    ]
    vids = [create("limit" + str(i)).split("/")[1] for i in range(21)]
    for p in success(api.get("papers?limit=100", headers=auth))["items"]:
        success(api.put(f"projects/{project}/papers/" + p["id"], headers=auth))
    body = {
        "kind": "compare",
        "project_id": project,
        "question": "方法",
        "dimensions": ["方法"],
    }

    def submit(payload):
        token = success(api.post("research/preview", headers=auth, json=payload))[
            "preview_id"
        ]
        request = dict(
            payload, preview_id=token, confirmed=True, approve=True, confirm_risk=True
        )
        return success(api.post("research", headers=key, json=request))

    for invalid in (vids, vids[:1], [vids[0]] * 2):
        assert (
            api.post(
                "research/preview", headers=auth, json=dict(body, versions=invalid)
            ).status_code
            >= 400
        )
    job = submit(dict(body, versions=vids[:20]))
    assert job["total"] == 21
    success(
        api.post("jobs/" + job["id"] + "/cancel", headers=auth, json={"attempt": 1})
    )
    queue.pop()()
    assert not tick() and not sent and len(calls) == 1
    # 先处理已取消的内部解析，确保没有外传。
    for _ in range(20):
        tick()
    assert not sent
    jid = submit(dict(body, versions=vids[:2]))["id"]
    with Sessions.begin() as db:
        db.query(Run).filter_by(version_id=vids[0]).update({"state": "failed"})
    assert tick()
    due()
    assert tick()
    queue.pop()()

    def latest():
        return success(api.get(f"projects/{project}/research", headers=auth))[0]

    assert latest()["state"] == "partial_success" and not latest()["result"].get(
        "summary"
    )
    submit(
        {"kind": "papers", "project_id": project, "source": jid, "versions": [vids[0]]}
    )
    assert tick()
    due()
    assert tick()
    queue.pop()()
    assert latest()["state"] == "succeeded" and len(sent) == 2
    assert [p["order"] for p in latest()["result"]["papers"]] == [2, 1]
    assert sum("逐维度" in c for c in calls) == 2
    with Sessions.begin() as db:
        j = db.get(Job, jid)
        j.state = "running"
        j.lease_until = now()
        recover(db)
    assert latest()["result"]["summary_error"]
