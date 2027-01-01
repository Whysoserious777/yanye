"""模拟检索与模型网关，验证选材边界、片段失效与分块解析。"""

import json
from uuid import uuid4

from test_reading import setup_model
from test_stage_one import success


def test_selected_sources(api, paper, monkeypatch):
    from app.modules.manuscript import chat_sources as src

    auth, create, _ = paper
    selected = create("use").split("/")[1]
    ignored = create("skip").split("/")[1]
    papers = success(api.get("papers", headers=auth))["items"]
    project = (
        "projects/"
        + success(api.post("projects", headers=auth, json={"title": "讨论"}))["id"]
    )
    for p in papers:
        success(api.put(project + "/papers/" + p["id"], headers=auth))
    pid = next(p["id"] for p in papers if p["current_version_id"] == selected)
    draft = success(
        api.post(
            project + "/manuscripts",
            headers=auth,
            json={"title": "写作", "papers": [pid], "language": "zh", "kind": "review"},
        )
    )
    base = "manuscripts/" + draft["id"] + "/discussions"

    followup = ["expand_topic:T1 runtime"]

    def reply(prompt):
        if "你是论文检索员" in prompt:
            if "new_evidence" in prompt:
                assert "benchmark" in prompt
                return json.dumps({"queries": followup})
            return json.dumps(
                {
                    "requests": [
                        {"kind": "metric", "query": "benchmark", "paper": 1},
                        {"kind": "metric", "query": "Benchmark", "paper": 1},
                        {"kind": "counter", "query": "limitations"},
                        {"query": "overflow"},
                    ]
                }
            )
        return '{"reply":"证据[1]"}'

    key, _, calls = setup_model(api, auth, monkeypatch, reply)
    headers = {**key, "If-Match": "1"}
    runs = {"a": selected, "b": ignored}
    monkeypatch.setattr(src.repo, "allowed_runs", lambda *_: runs)
    monkeypatch.setattr(src.embedding, "embed", lambda q: [[0]])
    queries = []

    def search(scope, vector, query, *, routes=None):
        queries.append(scope)
        if query.startswith("继续核实"):
            return []
        if query == "runtime":
            return ["a:3"]
        if query == "benchmark":
            return ["a:2", "b:1"]
        return ["b:2", "a:1"]

    monkeypatch.setattr(src.store, "search", search)

    def resolve(db, owner, keys, *, limit):
        assert set(keys) <= {"a:1", "a:2", "a:3"}
        return [
            {
                "version_id": selected,
                "page_no": 2,
                "ordinal": 3,
                "text": {
                    "a:1": "visible_content",
                    "a:2": "new_evidence",
                    "a:3": "runtime_results",
                }[key],
            }
            for key in keys
        ]

    monkeypatch.setattr(src.repo, "resolve", resolve)
    data = {"message": "地图 T1 找研究空白"}

    def preview():
        p = success(api.post(base + "/preview", headers=headers, json=data))
        assert p["papers"] == 1 and p["passages"][0]["page"] == 2
        assert selected in queries[-1] and ignored not in queries[-1]
        return dict(
            data,
            confirmed=True,
            evidence_keys=p["evidence_keys"],
            preview_id=p["preview_id"],
        )

    payload = preview()
    result = success(api.post(base, headers=headers, json=payload))
    assert result["turns"][0]["additional"] == 2
    assert result["turns"][0]["rounds"] == 3
    assert "runtime_results" in calls[-1]
    assert result["turns"][0]["requests"][0]["refs"] == [2]
    assert result["turns"][0]["requests"][1]["kind"] == "counter"
    assert result["turns"][0]["queries"] == [
        "[1] benchmark",
        "limitations",
        "expand_topic:T1 runtime",
    ]
    assert (
        len(queries) == 4
        and "new_evidence" in calls[-1]
        and "visible_content" in calls[-1]
        and selected not in calls[-1]
    )
    payload = preview()
    runs.pop("a")
    assert api.post(base, headers=headers, json=payload).status_code == 409
    assert len(calls) == 4
    runs["a"] = selected
    for followup, rounds, reason in [
        ([], 2, "模型未提出新的文献问题"),
        ([{"query": " BENCHMARK ", "paper": 1}], 2, "检索词重复"),
        (["accuracy"], 3, "未找到新的原文片段"),
    ]:
        checked = success(api.post(base, headers=headers, json=preview()))["turns"][0]
        assert checked["rounds"] == rounds
        assert checked["stop_reason"] == reason
        assert checked["additional"] == 1
    data.update(message="继续核实", thread=result["id"])
    followup = []
    empty = success(api.post(base + "/preview", headers=headers, json=data))
    assert not empty["passages"]
    recovered = success(
        api.post(
            base,
            headers=headers,
            json=dict(
                data, confirmed=True, evidence_keys=[], preview_id=empty["preview_id"]
            ),
        )
    )["turns"][-1]
    assert recovered["additional"] == 2
    assert "找研究空白" in calls[-3]
    assert "需要你确认" in calls[-1]
    data = {"message": "地图 T1 找研究空白"}
    runs.pop("a")

    # 即使当前检索没有命中，也要按论文版本隔离同模式和跨模式历史。
    data["thread"] = result["id"]
    for mode in ("direction", "outline"):
        data["mode"] = mode
        p = success(api.post(base + "/preview", headers=headers, json=data))
        assert p["history"] == 2
    next_version = str(uuid4())
    monkeypatch.setattr(src, "current_versions", lambda *_: {pid: next_version})
    runs.clear()
    for mode in ("direction", "outline"):
        data["mode"] = mode
        p = success(api.post(base + "/preview", headers=headers, json=data))
        assert p["history"] == 0
    saved = success(api.get(base + "/" + result["id"], headers=auth))
    assert saved["turns"][0]["answer"]["reply"] == "证据[1]"


def test_keyword_fallback(api, paper):
    from app.infrastructure.database.session import Sessions
    from app.modules.manuscript import lexical
    from test_reading import parse_ready

    auth, create, sent = paper
    path = create("lexical")
    version = path.split("/")[1]
    parse_ready(api, auth, path, sent)
    with Sessions() as db:
        hits = lexical.search(db, {version}, "双栏正文")
        assert hits
        keys = [k for _, k in hits]
        assert "双栏正文" in lexical.resolve(db, {version}, keys)[keys[0]]["text"]
        assert not lexical.resolve(db, {"00000000-0000-0000-0000-000000000000"}, keys)
        assert not lexical.resolve(db, {version}, [keys[0] + "0"])


def test_stream_chunks(monkeypatch):
    from app.modules.llm import streaming

    texts = []

    def request(url, limit, *, data, key, timeout, on_chunk):
        assert json.loads(data)["stream"]
        raw = b""
        for i, c in enumerate(['{"reply":"中文', '回复"}']):
            choice = {"delta": {"content": c}, "finish_reason": "stop" if i else None}
            raw += (
                b"data: "
                + json.dumps({"choices": [choice]}, ensure_ascii=False).encode()
                + b"\r\n\r\n"
            )
        raw += b"data: [DONE]\n"
        for byte in raw:
            on_chunk(bytes([byte]))
        return raw

    monkeypatch.setattr(streaming.outbound, "request", request)
    result = streaming.stream_chat("", {}, "mock", 1, texts.append)
    assert len(texts) == 2 and json.loads(result.content)["reply"] == "中文回复"
