from test_parsing import due, start
from test_stage_one import signup, success


def test_translation(api, paper, monkeypatch):
    from app.infrastructure.database.base import now
    from app.infrastructure.database.session import Sessions
    from app.modules.llm import gateway
    from app.modules.parsing.worker import tick
    from app.modules.task.model import Job
    from app.modules.translation import worker

    auth, create, _ = paper
    path = create("translate")
    url = path.removesuffix("parse") + "translation"
    assert api.get(url, headers=auth).status_code == 409
    success(start(api, auth, path, approve=True))
    tick()
    due()
    tick()
    key = {**auth, "X-Model-Key": "demo-only-private"}
    calls = []

    def chat(**args):
        calls.append(args["messages"][0]["content"])
        import json

        content = "测试译文"
        if args.get("translation"):
            content = "\n".join(
                json.dumps([json.loads(line)[0], "译文<sup>1</sup>"])
                for line in calls[-1].split("待译数据：\n")[1].splitlines()
            )
        return gateway.ChatResult(content, "stop", 5, 5, 10)

    monkeypatch.setattr(gateway, "chat", chat)
    profile = success(
        api.post(
            "models",
            headers=auth,
            json={
                "name": "测试",
                "model": "mock",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
            },
        )
    )
    pid = profile["id"]
    success(api.post("models/" + pid + "/test", headers=key, json={"revision": 1}))
    success(api.put("models/settings", headers=auth, json={"main_profile_id": pid}))

    def plan(last):
        data = {"first": 1, "last": last, "revision": 1, "profile_id": pid}
        info = success(api.post(url + "/preview", headers=auth, json=data))
        return dict(**data, preview_id=info["preview_id"])

    queue = []
    monkeypatch.setattr(
        worker.pool, "submit", lambda fn, *args: queue.append(lambda: fn(*args))
    )

    def run():
        queue.pop(0)()

    def read():
        return success(api.get(url, headers=auth))

    assert read()["total"] == 3
    assert api.get(url + "/pdf", headers=auth).status_code == 409
    success(api.post(url, headers=key, json=plan(1)))
    run()
    assert read()["completed"] == 1
    data = plan(3)
    assert api.post(url, headers=key, json=data).status_code == 409
    data["confirmed"] = True
    jid = success(api.post(url, headers=key, json=data))["id"]
    assert api.post(url, headers=key, json=data).status_code == 409
    success(api.post("jobs/" + jid + "/cancel", headers=auth, json={"attempt": 1}))
    run()
    assert len(calls) == 2

    def resume():
        assert (
            success(api.post(url, headers=key, json=dict(**plan(3), confirmed=True)))[
                "id"
            ]
            == jid
        )

    resume()
    with Sessions.begin() as db:
        db.get(Job, jid).lease_until = now()
        db.flush()
        worker.repo.recover(db)
    run()
    assert read()["jobs"][0]["risk"]
    resume()

    def broken(**args):
        raise ValueError()

    monkeypatch.setattr(gateway, "chat", broken)
    run()
    assert read()["jobs"][0]["state"] == "failed"

    def partial(**args):
        assert '["2.0"' in args["messages"][0]["content"]
        return gateway.ChatResult('["2.0","方法"]\n["3.0","未完', "length", 5, 5, 10)

    monkeypatch.setattr(gateway, "chat", partial)
    resume()
    run()
    assert read()["completed"] == 2
    assert read()["jobs"][0]["error_code"] == "OUTPUT_TRUNCATED"
    monkeypatch.setattr(gateway, "chat", chat)
    resume()
    run()
    assert '["2.0"' not in calls[-1] and '["3.0"' in calls[-1]
    assert read()["completed"] == 3 and len(calls) == 3
    assert success(api.get("jobs/" + jid, headers=auth))["state"] == "succeeded"
    assert api.get(url + "/pdf", headers=auth).content.startswith(b"%PDF")
    other = signup(api, "translatorOther")
    assert api.get(url, headers=other).status_code == 404
    assert api.get(url + "/pdf", headers=other).status_code == 404
    assert (
        api.post(url, headers={**other, "X-Model-Key": "fake"}, json=data).status_code
        == 404
    )


def test_planning_and_alignment():
    from types import SimpleNamespace

    from app.modules.translation.batch import decode, reference, schedule

    rows = [
        SimpleNamespace(text=s, section_path=s if s in ("A", "B") else "")
        for s in [
            "A",
            "x" * 1800,
            "y" * 1800,
            "B",
            "z" * 1800,
            "q" * 1800,
            "w" * 1800,
            "v" * 1800,
        ]
    ]
    items = [(i, 0, r.text) for i, r in enumerate(rows, 1)]
    assert len(schedule(items, rows, 65536, 32768)) == 1
    batches = schedule(items, rows, 8192, 4096)
    assert batches[1].items[0][0] == 4
    assert [item for b in batches for item in b.items] == items
    assert all(b.maximum <= 4096 and b.maximum + b.inputs <= 8192 for b in batches)
    assert decode(items, '["1.0","一"]\n["1.0","二"]') == {}
    assert decode(items, '["2.0","二"]\n["1.0","一"]') == {}
    assert decode(items, '["9.0","一"]') == {}
    assert decode(items, '["1.0","一"]\n["3.0","三"]') == {(1, 0): "一", (3, 0): "三"}
    terms = {}
    reference([(1, 0, "Federated learning (FL)")], {(1, 0): "联邦学习（FL）"}, terms)
    assert terms["FL"] == "联邦学习"


def test_translation_pdf_pages():
    import re

    from app.modules.translation.pdf import markup, render

    assert markup("A<sup>1</sup><img/>") == "A<sup>1</sup>&lt;img/&gt;"
    rows = [
        {"text": "你好<sub>2</sub>", "page": i, "heading": False} for i in [1, 1, 2]
    ]
    assert len(re.findall(rb"/Type\s*/Page\b", render(rows))) == 2
    rows[0]["text"] = "中文" * 3000
    assert len(re.findall(rb"/Type\s*/Page\b", render(rows))) > 2


def test_small_window_messages():
    from types import SimpleNamespace

    import pytest
    from app.core.exceptions import BusinessError
    from app.modules.translation.batch import schedule

    rows = [SimpleNamespace(text="，" * 2000, section_path="")]
    item = [(1, 0, rows[0].text)]
    with pytest.raises(BusinessError) as exc:
        schedule(item, rows, 65536, 4096)
    assert "输出上限" in exc.value.message
    with pytest.raises(BusinessError) as exc:
        schedule(item, rows, 8192, 4096)
    assert "上下文上限" in exc.value.message


def test_bibliography_keeps_only_entries():
    from types import SimpleNamespace

    from app.modules.translation.service import preserved

    def row(ordinal, text, section="论文 / REFERENCES"):
        return SimpleNamespace(ordinal=ordinal, text=text, section_path=section)

    # 新解析：ref_text 条目带标记，作者简介没有任何标记，应继续翻译。
    rows = [
        row(1, "REFERENCES"),
        row(2, "[1] W. Zheng et al., Secure aggregation."),
        row(3, "K. Bonawitz et al., Practical secure aggregation."),
        row(4, "原文图片"),
        row(5, "Yingjiu Li (Member, IEEE) is currently a professor."),
    ]
    visuals = [
        {"kind": "ref_text", "anchor": 2, "labelled": False},
        {"kind": "ref_text", "anchor": 3, "labelled": False},
        {"kind": "image", "anchor": 4, "labelled": False},
    ]
    assert preserved(rows, visuals) == {
        1: "参考文献",
        2: rows[1].text,
        3: rows[2].text,
        4: "原文图片",
    }

    # 旧解析没有 ref_text 标记，按编号识别文献条目；作者简介与附录正文应翻译。
    legacy = [
        row(1, "REFERENCES"),
        row(2, "[1] W. Zheng et al., Secure aggregation."),
        row(3, "2. K. Bonawitz et al., Practical secure aggregation."),
        row(4, "Yinbin Miao (Member, IEEE) received the Ph.D. degree."),
        row(5, "Appendix", "论文 / Appendix"),
        row(6, "1. Proof of Theorem 1"),
    ]
    assert preserved(legacy, []) == {
        1: "参考文献",
        2: legacy[1].text,
        3: legacy[2].text,
    }

    # 旧解析的参考文献以原页截图展示时只保留标题，其后的正文继续翻译。
    recovered = [row(1, "REFERENCES"), row(2, "正文")]
    assert preserved(
        recovered, [{"kind": "references", "anchor": 1, "page": 1, "after": True}]
    ) == {1: "参考文献"}


def test_figures_and_bibliography(api, paper, monkeypatch):
    import json
    from io import BytesIO
    from zipfile import ZipFile

    from app.modules.llm import gateway
    from app.modules.parsing import mineru
    from app.modules.parsing.worker import tick
    from app.modules.translation import worker

    auth, create, _ = paper
    path = create("figures")
    url = path.removesuffix("parse") + "translation"
    data = BytesIO()
    blocks = [
        {"type": "image", "image_caption": ["Fig. 1. Architecture"]},
        {
            "type": "image",
            "image_caption": ["Table 1. Accuracy"],
            "table_body": '<table><tr><th colspan="2">A &amp; B</th></tr>'
            "<tr><td>1</td><td>2</td></tr></table>",
        },
        {"type": "text", "text": "References", "text_level": 1},
        {"type": "list", "sub_type": "ref_text", "list_items": ["[1] Unchanged Works"]},
        {"type": "text", "text": "Jane Doe (Member, IEEE) received the Ph.D. degree."},
        {"type": "text", "text": "Appendix", "text_level": 1},
    ]
    with ZipFile(data, "w") as z:
        z.writestr(
            "content_list.json",
            json.dumps(
                [dict(**b, page_idx=0, bbox=[20, 20, 950, 950]) for b in blocks]
            ),
        )
    monkeypatch.setattr(mineru, "poll", lambda _: mineru.paragraphs(data.getvalue()))
    success(start(api, auth, path, approve=True))
    tick()
    due()
    tick()
    items = success(api.get(url, headers=auth))["items"]
    assert [r["text"] for r in items] == [
        None,
        None,
        "参考文献",
        "[1] Unchanged Works",
        None,
        None,
    ]
    assert [r["preserved"] for r in items] == [
        False,
        False,
        True,
        True,
        False,
        False,
    ]
    table = items[1]["visuals"][0]
    assert table["kind"] == "table"
    assert table["cells"][0][0] == {
        "text": "A & B",
        "header": True,
        "colspan": 2,
        "rowspan": 1,
    }
    assert table["cells"][1][1]["text"] == "2"
    assert api.get(url + "/visuals/0", headers=auth).content.startswith(b"\xff\xd8")
    assert (
        api.get(url + "/visuals/1", headers=signup(api, "figOther")).status_code == 404
    )
    assert api.get(url + "/visuals/2", headers=auth).status_code == 404
    key = {**auth, "X-Model-Key": "demo-only-private"}
    prompts = []

    def chat(**args):
        if args.get("translation"):
            prompts.append(args["messages"][0]["content"])
        return gateway.ChatResult(
            '["1.0","图一"]\n["2.0","表一"]\n["5.0","作者简介"]\n["6.0","附录"]',
            "stop",
            1,
            1,
            2,
        )

    monkeypatch.setattr(gateway, "chat", chat)
    pid = success(
        api.post(
            "models",
            headers=auth,
            json={
                "name": "图",
                "model": "mock",
                "provider": "openai",
                "base_url": "https://api.openai.com/v1",
            },
        )
    )["id"]
    success(api.post("models/" + pid + "/test", headers=key, json={"revision": 1}))
    success(api.put("models/settings", headers=auth, json={"main_profile_id": pid}))
    payload = {"first": 1, "last": 6, "profile_id": pid, "revision": 1}
    info = success(api.post(url + "/preview", headers=auth, json=payload))
    monkeypatch.setattr(worker.pool, "submit", lambda fn, *args: fn(*args))
    success(
        api.post(
            url,
            headers=key,
            json=dict(**payload, preview_id=info["preview_id"], confirmed=True),
        )
    )
    assert (
        "Architecture" in prompts[0]
        and "Accuracy" in prompts[0]
        and "Jane Doe" in prompts[0]
        and "Unchanged Works" not in prompts[0]
    )
    assert b"/Subtype /Image" in api.get(url + "/pdf", headers=auth).content
