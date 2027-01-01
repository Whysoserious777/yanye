"""第一阶段接口验收。每次运行均创建独立的数据库和原件目录。"""

import os
import secrets
import sys
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema

BACKEND = Path(__file__).resolve().parents[1] / "backend"


def isolated_schema():
    # 仅显式启用此模式时，从本地项目配置读取专用库连接。
    raw = dotenv_values(BACKEND / ".env", interpolate=False).get("DATABASE_URL")
    if not raw:
        pytest.fail("backend/.env 未指定专用 PostgreSQL 连接。")
    url = make_url(raw)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in ("localhost", "127.0.0.1", "::1", "192.168.150.101")
        or url.database != "thesis_assistant"
        or url.username != "thesis_app"
        or url.query
    ):
        pytest.fail(
            "仅允许本机或指定虚拟机的 thesis_app 连接到 thesis_assistant，且连接不含其他选项。"
        )
    schema = "test_stage1_" + secrets.token_hex(10)
    url = url.update_query_dict({"options": f"-csearch_path={schema}"})
    engine = create_engine(url)
    try:
        with engine.begin() as conn:
            identity = conn.exec_driver_sql(
                "SELECT current_database(), current_user, current_setting('search_path')"
            ).one()
            if tuple(identity) != ("thesis_assistant", "thesis_app", schema):
                pytest.fail("数据库、用户或检索路径不符合测试环境要求。")
            conn.execute(CreateSchema(schema))
            if conn.exec_driver_sql("SELECT current_schema()").scalar_one() != schema:
                pytest.fail("无法切换至独立验收 schema。")
    finally:
        engine.dispose()
    print(f"独立验收 schema 为 {schema}")
    return url.render_as_string(hide_password=False)


def test_database(root):
    # 只接受显式传入的本机空测试库，绝不继承开发或生产 DATABASE_URL。
    value = os.getenv("TEST_DATABASE_URL")
    if os.getenv("TEST_PG_SCHEMA") == "1":
        if value:
            pytest.fail(
                "TEST_DATABASE_URL 和 TEST_PG_SCHEMA 两种验收模式不能同时启用。"
            )
        return isolated_schema()
    if not value:
        return f"sqlite:///{(root / 'test.db').as_posix()}"
    url = make_url(value)
    if (
        url.drivername != "postgresql+psycopg"
        or url.host not in ("localhost", "127.0.0.1", "::1")
        or not (url.database or "").startswith("test_")
        or url.query
    ):
        pytest.fail("须使用本机空 PostgreSQL 数据库，名称以 test_ 开头且无连接选项。")
    engine = create_engine(url)
    try:
        if inspect(engine).get_table_names():
            pytest.fail("验收数据库必须为空，请指定新的测试库。")
    finally:
        engine.dispose()
    return value


@pytest.fixture(scope="session")
def api():
    if {"app.core.config", "app.infrastructure.database.session"} & sys.modules.keys():
        pytest.fail("请在独立进程中运行此验收套件，避免复用已有数据库连接。")
    root = Path(tempfile.mkdtemp(prefix="paper-acceptance-"))
    print(f"验收数据位于 {root}")
    with pytest.MonkeyPatch.context() as env:
        env.chdir(BACKEND)
        env.syspath_prepend(str(BACKEND))
        env.setenv("DATABASE_URL", test_database(root))
        env.setenv("FILE_ROOT", str(root / "files"))
        env.setenv("JWT_SIGNING_KEY", secrets.token_hex(32))
        # 日常回归使用缩小的账号配额，完整验收按默认 500 MB 实测。
        limit = 500_000_000 if os.getenv("FULL_QUOTA") == "1" else 30_000_000
        env.setenv("STORAGE_LIMIT_BYTES", str(limit))
        env.setenv("MAX_FILE_BYTES", "30000000")
        command.upgrade(Config("alembic.ini"), "head")
        from app.main import app

        with TestClient(app, base_url="http://testserver/api/v1/") as client:
            yield client


def sample():
    import json
    from io import BytesIO
    from zipfile import ZipFile

    buf = BytesIO()
    with ZipFile(buf, "w") as z:
        z.writestr(
            "paper_content_list.json",
            json.dumps(
                [
                    {
                        "type": "text",
                        "text": "摘要",
                        "text_level": 1,
                        "page_idx": 0,
                        "bbox": [1, 2, 30, 50],
                    },
                    {"type": "text", "text": "双栏正文", "page_idx": 1},
                    {"type": "text", "text": "无页码"},
                ]
            ),
        )
    return buf.getvalue()


@pytest.fixture
def paper(api, monkeypatch):
    from uuid import uuid4

    from app.modules.parsing import mineru
    from test_stage_one import pdf, signup, success, upload

    auth = signup(api, "parse" + uuid4().hex[:10])
    sent = []

    def transfer(method, url, body=None, **kwargs):
        if method == "POST":
            return b'{"code":0,"data":{"batch_id":"b1","file_urls":["https://example.test/file"]}}'
        if method == "PUT":
            sent.append(body)
            return b""
        if url.endswith("b1"):
            return b'{"code":0,"data":{"extract_result":[{"state":"done","full_zip_url":"https://example.test/file"}]}}'
        return sample()

    monkeypatch.setattr(mineru, "transfer", transfer)

    def create(tag):
        return (
            "versions/"
            + success(upload(api, auth, pdf(tag)))["current_version_id"]
            + "/parse"
        )

    return auth, create, sent
