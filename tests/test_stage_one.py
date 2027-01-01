"""使用真实迁移、数据库和文件系统验证第一阶段业务流程。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

PASSWORD = "仅用于验收 Testing !"


def pdf(tag="sample", size=1024):
    """生成指定字节数的单页 PDF，交叉引用表的偏移量按实际内容计算。"""
    data = bytearray(b"%PDF-1.4\n%" + tag.encode() + b"\n")
    offsets = []
    for i, body in enumerate(
        (
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Resources << >> >>",
        ),
        start=1,
    ):
        offsets.append(len(data))
        data.extend(f"{i} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = b"xref\n0 4\n0000000000 65535 f \n"
    xref += b"".join(f"{n:010} 00000 n \n".encode() for n in offsets)
    xref += b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n"
    offset = size - len(xref) - len(b"0000000000\n%%EOF\n")
    assert offset > len(data)
    return bytes(data).ljust(offset) + xref + f"{offset:010}\n%%EOF\n".encode()


def success(response):
    assert response.is_success, (response.status_code, response.text[:500])
    return response.json()


def signup(api, name, password=PASSWORD):
    result = success(
        api.post(
            "auth/register",
            json={
                "username": name,
                "password": password,
                "confirm_password": password,
            },
        )
    )
    return {"Authorization": f"Bearer {result['access_token']}"}


def upload(api, auth, content, paper=None):
    return api.post(
        f"papers/{paper}/versions" if paper else "papers",
        headers=auth,
        files={"file": ("样本.pdf", content, "application/pdf")},
    )


def used(api, auth):
    return success(api.get("me/storage", headers=auth))["used_bytes"]


@pytest.mark.parametrize("length", [7, 8, 16, 17, 64])
def test_password_bounds(api, length):
    password = "中" * (length - 2) + " !"
    result = api.post(
        "auth/register",
        json={
            "username": f"bounds{length}",
            "password": password,
            "confirm_password": password,
        },
    )
    valid = length in (8, 16)
    assert result.status_code == (201 if valid else 422)
    login = api.post(
        "auth/login", json={"username": f"bounds{length}", "password": password}
    )
    assert login.status_code == (200 if valid else 422)
    auth = signup(api, f"changebounds{length}")
    body = {
        "old_password": PASSWORD,
        "new_password": password,
        "confirm_password": password,
    }
    if not valid:
        invalid_old = {
            "old_password": password,
            "new_password": PASSWORD,
            "confirm_password": PASSWORD,
        }
        assert (
            api.post("me/password", headers=auth, json=invalid_old).status_code == 422
        )
    changed = api.post("me/password", headers=auth, json=body)
    assert changed.is_success if valid else changed.status_code == 422


def test_login_logout(api):
    original = signup(api, "sessionuser")
    login = success(
        api.post("auth/login", json={"username": "sessionuser", "password": PASSWORD})
    )
    auth = {"Authorization": f"Bearer {login['access_token']}"}
    assert success(api.get("me", headers=auth))["username"] == "sessionuser"
    assert api.post("auth/logout", headers=auth).is_success
    assert api.get("me", headers=auth).status_code == 401
    assert api.get("me", headers=original).status_code == 200


def test_signup_validation(api):
    body = {"username": "validated", "password": PASSWORD, "confirm_password": PASSWORD}
    invalid = api.post(
        "auth/register", json={**body, "confirm_password": PASSWORD + "x"}
    )
    assert invalid.status_code == 422 and PASSWORD not in invalid.text
    result = success(api.post("auth/register", json=body))
    assert "password_hash" not in result["user"]
    assert api.post("auth/register", json=body).status_code == 409


def test_password_change_and_profile(api):
    auth = signup(api, "change")
    assert success(api.get("health"))["status"] == "ok"
    profile = success(api.patch("me", headers=auth, json={"nickname": "研究者"}))
    assert profile["nickname"] == "研究者" and profile["role"] == "user"
    credentials = {"username": "change", "password": PASSWORD}
    new_password = PASSWORD + "二"
    change = {
        "old_password": PASSWORD,
        "new_password": new_password,
        "confirm_password": new_password,
    }
    wrong = {**change, "old_password": PASSWORD + "错"}
    assert api.post("me/password", headers=auth, json=wrong).status_code == 403
    previous = success(api.post("auth/login", json=credentials))
    old_auth = {"Authorization": f"Bearer {previous['access_token']}"}
    assert api.post("me/password", headers=auth, json=change).is_success
    assert api.get("me", headers=old_auth).status_code == 401
    assert api.get("me", headers=auth).status_code == 200
    assert api.post("auth/login", json=credentials).status_code == 401
    assert api.post(
        "auth/login", json={**credentials, "password": new_password}
    ).is_success


def test_account_isolation_and_project_reuse(api):
    owner = signup(api, "owner")
    other = signup(api, "other")
    content = pdf("private")
    paper = success(upload(api, owner, content))
    path = f"papers/{paper['id']}"
    file = f"versions/{paper['current_version_id']}/file"
    for title in ("课题甲", "课题乙"):
        project = success(api.post("projects", headers=owner, json={"title": title}))
        linked = f"projects/{project['id']}/papers"
        for _ in range(2):
            assert api.put(f"{linked}/{paper['id']}", headers=owner).is_success
        items = success(api.get(linked, headers=owner))["items"]
        assert [item["id"] for item in items] == [paper["id"]]
        assert api.get(linked, headers=other).status_code == 404
    foreign = success(api.post("projects", headers=other, json={"title": "外部课题"}))
    assert api.put(f"projects/{foreign['id']}/{path}", headers=other).status_code == 404
    assert api.get(file).status_code == 401
    denied = api.get(file, headers={**other, "Range": "bytes=0-99"})
    assert denied.status_code == 404 and b"%PDF" not in denied.content
    assert api.get(f"{path}/versions", headers=other).status_code == 405
    assert (
        api.patch(path, headers=other, json={"title": "别人的题名"}).status_code == 404
    )
    assert upload(api, other, content, paper["id"]).status_code == 404
    assert not success(api.get("papers", headers=other))["items"]
    assert used(api, other) == 0
    assert success(upload(api, other, content))["id"] != paper["id"]
    assert used(api, other) == used(api, owner) == len(content)
    assert api.post("auth/logout", headers=owner).is_success
    assert api.get(file, headers=owner).status_code == 401


def test_single_full_text(api):
    auth = signup(api, "metadata")
    metadata = {"title": "第一份题录", "doi": "10.1000/alpha"}
    paper = success(api.post("papers", headers=auth, json=metadata))
    assert paper["current_version_id"] is None and used(api, auth) == 0
    pid = paper["id"]
    assert success(api.post("papers", headers=auth, json=metadata))["id"] == pid
    assert (
        success(api.patch(f"papers/{pid}", headers=auth, json={"year": 2024}))["year"]
        == 2024
    )
    first = success(
        api.post(
            f"papers/{pid}/versions",
            headers=auth,
            data={
                "year": 2020,
                "authors": "Jane",
                "venue": "Research",
                "abstract": "Summary",
            },
            files={"file": ("first.pdf", pdf("first"), "application/pdf")},
        )
    )
    assert first["year"] == 2024 and first["authors"] == "Jane"
    assert first["venue"] == "Research" and first["abstract"] == "Summary"
    assert success(upload(api, auth, pdf("first")))["id"] == pid
    for tag in ("first", "second"):
        assert upload(api, auth, pdf(tag), pid).status_code == 409
    assert api.get(f"papers/{pid}/versions", headers=auth).status_code == 405
    conflict = api.post(
        "papers",
        headers=auth,
        data=metadata,
        files={"file": ("second.pdf", pdf("second"), "application/pdf")},
    )
    assert conflict.status_code == 409
    assert used(api, auth) == len(pdf("first"))
    result = api.get(f"versions/{first['current_version_id']}/file", headers=auth)
    assert result.content == pdf("first")


def test_paper_identity(api):
    auth = signup(api, "identity")
    original = {"title": "同名研究", "source": "arxiv", "source_id": "2501.10000"}
    first = success(api.post("papers", headers=auth, json=original))
    changed = {**original, "title": "修改题名后的研究"}
    assert success(api.post("papers", headers=auth, json=changed))["id"] == first["id"]
    same_title = {**original, "source_id": "2501.20000"}
    assert (
        success(api.post("papers", headers=auth, json=same_title))["id"] != first["id"]
    )
    assert len(success(api.get("papers", headers=auth))["items"]) == 2


@pytest.mark.parametrize("start,end", [(0, 8), (100, 1023)])
def test_pdf_range(api, start, end):
    auth = signup(api, f"range{start}")
    content = pdf()
    paper = success(upload(api, auth, content))
    path = f"versions/{paper['current_version_id']}/file"
    response = api.get(path, headers={**auth, "Range": f"bytes={start}-{end}"})
    assert response.status_code == 206
    assert response.headers["content-range"] == f"bytes {start}-{end}/{len(content)}"
    assert response.content == content[start : end + 1]
    assert api.get(path, headers={**auth, "Range": "bytes=1024-"}).status_code == 416


def test_file_limits_and_failed_replace(api):
    auth = signup(api, "filelimits")
    assert upload(api, auth, b"not a PDF").is_client_error
    assert used(api, auth) == 0
    paper = success(upload(api, auth, pdf(size=30_000_000)))
    rejected = upload(api, auth, pdf(size=31_000_000), paper["id"])
    assert rejected.status_code == 413 and rejected.json()["code"] == "FILE_TOO_LARGE"
    assert used(api, auth) == 30_000_000
    current = success(api.get("papers", headers=auth))["items"][0]
    assert current["current_version_id"] == paper["current_version_id"]


def test_concurrent_uploads(api):
    auth = signup(api, "concurrent")
    limit = success(api.get("me/storage", headers=auth))["limit_bytes"]
    assert limit in (30_000_000, 500_000_000)
    # 保留 10 MB 空间，让两个不同的 10 MB 文件同时竞争最后的额度。
    remaining = limit - 10_000_000
    while remaining:
        size = min(30_000_000, remaining)
        success(upload(api, auth, pdf(f"seed{remaining}", size)))
        remaining -= size
    assert used(api, auth) == limit - 10_000_000
    barrier = Barrier(2, timeout=15)

    def contender(tag):
        body = pdf(tag, 10_000_000)
        barrier.wait()
        return upload(api, auth, body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(contender, ["first", "second"]))
    assert sum(r.is_success for r in results) == 1
    failed = next(r for r in results if not r.is_success)
    assert failed.status_code == 413 and failed.json()["code"] == "QUOTA_EXCEEDED"
    assert used(api, auth) == limit


def test_login_throttling(api):
    signup(api, "throttled")
    body = {"username": "throttled", "password": "invalid-password"}
    attempts = [api.post("auth/login", json=body).status_code for _ in range(6)]
    assert attempts[0] == 401 and attempts[-1] == 429
