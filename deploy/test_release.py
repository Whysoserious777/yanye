"""发布流程的隔离验收，不连接 Docker 或真实数据库。"""

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "deploy"))
import release as r


def test_scope():
    data = r.pack(ROOT)
    assert data == r.pack(ROOT)
    _, files = r.unpack(data, ROOT)
    assert not any(k.endswith((".md", ".pdf", ".env", ".pem")) for k in files)
    assert "deploy/release.py" not in files
    assert "web/src/features/Library.vue" in files
    assert b"compose.yaml" in data
    assert b"POSTGRES_PASSWORD" not in data


def change(mutator):
    pins, files = json.loads(r.pack(ROOT).split(b"\n", 1)[1])
    mutator(pins, files)
    body = json.dumps([pins, files]).encode()
    return r.digest(body).encode() + b"\n" + body


@pytest.mark.parametrize(
    "name",
    [
        "../etc/passwd",
        "web/src/../../x.ts",
        "/root/x.py",
        "web/src/.env",
        "backend/app/test.pem",
        "compose.yaml",
        "Dockerfile",
        "backend/migrations/env.py",
        "web/src/test.md",
    ],
)
def test_rejected(name):
    data = change(lambda p, f: f.update({name: "QQ=="}))
    with pytest.raises(ValueError, match="未授权"):
        r.unpack(data, ROOT)


def test_mismatch():
    with pytest.raises(ValueError, match="校验失败"):
        r.unpack(r.pack(ROOT) + b"x", ROOT)
    with pytest.raises(ValueError, match="不同"):
        r.unpack(change(lambda p, f: p.update({"Dockerfile": "changed"})), ROOT)


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "ROOT", ROOT)
    monkeypatch.setattr(r, "STORE", tmp_path)
    monkeypatch.setattr(r.os, "umask", lambda value: None)
    monkeypatch.setattr(
        r.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 10**10})
    )
    if sys.platform == "win32":
        monkeypatch.setitem(
            sys.modules,
            "fcntl",
            type("Lock", (), {"LOCK_EX": 1, "LOCK_NB": 2, "flock": lambda *args: None}),
        )
    return tmp_path


def test_failed_build(isolated, monkeypatch):
    calls = []

    def fail(*args):
        calls.append(args[0])
        raise OSError("构建失败")

    monkeypatch.setattr(r, "docker", fail)
    with pytest.raises(OSError, match="构建失败"):
        r.release("publish", r.pack(ROOT))
    assert calls == ["build"]


def test_failed_switch(isolated, monkeypatch):
    calls = []
    monkeypatch.setattr(r, "snapshot", lambda: "旧镜像")

    def switch(folder, images):
        calls.append(images)
        if images == "新镜像":
            raise OSError("不健康")

    monkeypatch.setattr(r, "switch", switch)
    with pytest.raises(OSError, match="不健康"):
        r.activate(isolated, "新镜像")
    assert calls == ["新镜像", "旧镜像"]
    assert not (isolated / "success").exists()


def test_publish_rollback(isolated, monkeypatch):
    builds = []
    switched = []
    monkeypatch.setattr(r, "docker", lambda *args: builds.append(args))
    monkeypatch.setattr(r, "snapshot", lambda: {"api": "历史版本"})
    monkeypatch.setattr(r, "switch", lambda folder, images: switched.append(images))
    packet = r.pack(ROOT)
    r.release("check", packet)
    assert not builds and not switched
    r.release("publish", packet)
    assert [args[2] for args in builds] == list(r.SERVICES)
    assert set(switched[0]) == set(r.SERVICES)
    r.release("rollback", b"")
    assert switched[-1] == {"api": "历史版本"}
