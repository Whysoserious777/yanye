from test_stage_one import signup, success


def test_connect(api, monkeypatch):
    from app.modules.llm import gateway

    auth = signup(api, "modelconnect")
    headers = {**auth, "X-Model-Key": "fake-key-123"}
    endpoint = {"provider": "custom", "base_url": "https://example.org/v1"}
    calls = []

    def request(url, limit, *, key):
        calls.append(url)
        assert key == headers["X-Model-Key"]
        return b'{"data":[{"id":"b"},{"id":"a"},{"id":"a"},{}]}'

    monkeypatch.setattr(gateway.outbound, "request", request)

    def discover():
        return api.post("models/discover", json=endpoint, headers=headers)

    assert api.post("models/discover", json=endpoint, headers=auth).status_code == 422
    assert success(discover())["models"] == ["a", "b"]
    assert calls == ["https://example.org/v1/models"]
    assert not success(api.get("models", headers=auth))["items"]
    monkeypatch.setattr(
        gateway.outbound,
        "request",
        lambda *a, **kw: b'{"data":[{"id":"fake-key-123"}]}',
    )
    bad = discover()
    assert bad.status_code == 502 and "fake-key" not in bad.text

    def chat(**kw):
        if kw["profile"].model == "bad":
            raise gateway.outbound.ExternalError("AUTH_FAILED", "认证失败")
        return gateway.ChatResult("ok", "stop", 1, 1, 2)

    monkeypatch.setattr(gateway, "chat", chat)
    body = dict(**endpoint, name="demo", model="a")
    p = success(api.post("models", headers=headers, json=body))
    assert p["tested"]
    path = "models/" + p["id"]
    rename = {"name": "新名称", "previous_name": p["name"], "revision": 1}
    renamed = success(api.patch(path + "/name", headers=auth, json=rename))
    assert renamed == {**p, "name": "新名称"}
    assert api.patch(path + "/name", headers=auth, json=rename).status_code == 409
    p = renamed
    body.update(model="bad", revision=1)
    assert api.patch(path, headers=headers, json=body).status_code == 502
    assert success(api.get("models", headers=auth))["items"] == [p]
    body.update(model="b")
    updated = success(api.patch(path, headers=headers, json=body))
    assert updated["revision"] == 2 and updated["tested"]


def test_catalog_no_redirect(api, monkeypatch):
    import pytest
    from app.infrastructure import http

    calls = []

    class Mock:
        status = 302

        def __init__(self, host, **kw):
            calls.append(host)

        def request(self, method, path, data, headers):
            assert method == "GET" and headers["Authorization"] == "Bearer demo"

        def getresponse(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def close(self):
            pass

    monkeypatch.setattr(http, "PublicConnection", Mock)
    with pytest.raises(http.ExternalError):
        http.request("https://example.org/v1/models", 100, key="demo")
    assert calls == ["example.org"]
