from test_reading import setup_model
from test_stage_one import signup, success


def test_conversation_history(api, paper, monkeypatch):
    auth, create, _ = paper
    path = create("conversation").replace("/parse", "")
    key, pid, calls = setup_model(
        api,
        auth,
        monkeypatch,
        '{"answer":"S<sub>1</sub> 与 x<sup>2</sup> [1]","used":[1]}',
    )
    data = {
        "profile_id": pid,
        "revision": 1,
        "save_history": True,
        "mode": "selection",
        "question": "解释一下信号",
        "selection": {"text": "第一段内容", "page_no": 1},
    }

    def ask():
        return api.post(path + "/ask", headers=key, json=data)

    listing = path + "/conversations"
    assert success(api.get(listing, headers=auth)) == []
    answer = success(ask())
    cid = answer["conversation"]["id"]
    url = listing + "/" + cid
    assert answer["number"] == 1
    data.update(conversation_id=cid, question="它的含义？")
    assert success(ask())["number"] == 2
    assert "解释一下信号" in calls[-1] and "S<sub>1" in calls[-1]
    data["selection"]["text"] = "第二段内容"
    assert success(ask())["number"] == 3
    assert "解释一下信号" not in calls[-1] and "第一段内容" not in calls[-1]
    detail = success(api.get(url, headers=auth))
    assert len(detail["turns"]) == 3
    assert detail["turns"][0]["evidence"] == answer["evidence"]
    assert "demo-only-private" not in str(detail)
    other = signup(api, "otherchat")
    assert api.get(url, headers=other).status_code == 404
    assert api.patch(url, headers=other, json={"title": "错误"}).status_code == 404
    other_path = create("otherchat").replace("/parse", "")
    assert (
        api.get(other_path + "/conversations/" + cid, headers=auth).status_code == 404
    )
    assert api.post(other_path + "/ask", headers=key, json=data).status_code == 404
    success(
        api.patch(url, headers=auth, json={"title": " 信号分析 ", "archived": True})
    )
    item = success(api.get(listing, headers=auth))[0]
    assert item["title"] == "信号分析" and item["archived"]
    size = len(calls)
    assert ask().status_code == 409 and len(calls) == size
    success(api.patch(url, headers=auth, json={"archived": False}))
    assert success(ask())["number"] == 4
    data.pop("conversation_id")
    assert success(ask())["conversation"]["id"] != cid
    assert "历史" not in calls[-1]
    assert len(success(api.get(listing, headers=auth))) == 2


def test_branch_and_remove_in_isolated_chat(api, paper, monkeypatch):
    auth, create, _ = paper
    path = create("branch").replace("/parse", "")
    key, pid, calls = setup_model(
        api, auth, monkeypatch, '{"answer":"证据[1]","used":[1]}'
    )
    data = {
        "profile_id": pid,
        "revision": 1,
        "save_history": True,
        "mode": "selection",
        "selection": {"text": "同一选段", "page_no": 1},
    }

    def ask(question, cid=None):
        return success(
            api.post(
                path + "/ask",
                headers=key,
                json={
                    **data,
                    "question": question,
                    "conversation_id": cid,
                },
            )
        )

    first = ask("首轮内容")
    cid = first["conversation"]["id"]
    second = ask("仅原会话的内容", cid)
    base = path + "/conversations/"
    source = base + cid
    outsider = signup(api, "outsiderchat")
    assert api.post(source + "/branches/1", headers=outsider).status_code == 404
    assert api.delete(source + "?expected_turns=2", headers=outsider).status_code == 404
    assert api.post(source + "/branches/3", headers=auth).status_code == 404
    assert api.delete(source + "?expected_turns=1", headers=auth).status_code == 409
    count = len(calls)
    success(api.patch(source, headers=auth, json={"archived": True}))
    fork = success(api.post(source + "/branches/1", headers=auth))
    assert len(calls) == count and not fork["archived"]
    assert fork["id"] != cid and len(fork["turns"]) == 1
    assert fork["turns"][0]["evidence"] == first["evidence"]
    assert ask("分支追问", fork["id"])["number"] == 2
    assert "首轮内容" in calls[-1] and "仅原会话的内容" not in calls[-1]
    assert (
        success(api.get(source, headers=auth))["turns"][1]["question"]
        == "仅原会话的内容"
    )
    assert api.delete(source + "?expected_turns=2", headers=auth).status_code == 204
    assert api.get(source, headers=auth).status_code == 404
    assert (
        api.get("evidence/" + first["evidence"][0]["id"], headers=auth).status_code
        == 200
    )
    assert (
        api.get("evidence/" + second["evidence"][0]["id"], headers=auth).status_code
        == 404
    )
    assert (
        success(api.get(base + fork["id"], headers=auth))["turns"][1]["question"]
        == "分支追问"
    )
    assert ask("再次追问", fork["id"])["number"] == 3
