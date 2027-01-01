"""在隔离服务验证：正文状态尚未加载时保存设置，不剔除已归档论文。

用法：先启动前端（默认 5173，可用 WEB_PORT 指定），再执行本脚本。
设置 WITHOUT_FIX=1 会在请求层去掉修复代码，用于确认本脚本能复现原问题。
回归背景：正文页异步上报是否已有正文，刷新或切换文稿后的短时间内页面并不知情，
此前保存设置会把已归档论文当作失效论文剔除，被接口以 HAS_BODY 拒绝。
"""

import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv/Scripts/python.exe"
WEB = f"http://127.0.0.1:{int(os.getenv('WEB_PORT', '5173'))}"

# 直接写入已有正文并归档一篇论文，等效于论文删除后留下的文稿。
SEED = '''
import sys
from types import SimpleNamespace
from uuid import uuid4
from app.infrastructure.database.session import Sessions
from app.modules.manuscript import editor
from app.modules.manuscript.model import Manuscript

key = sys.argv[1]
pid = str(uuid4())
with Sessions.begin() as db:
    draft = db.get(Manuscript, key)
    draft.papers = [pid]
    draft.doc_json = [{"title": "方法", "text": "正文[1]"}]
    editor.archive_paper(
        db,
        SimpleNamespace(
            id=pid,
            owner_id=draft.owner_id,
            title="留存论文",
            authors="甲",
            year=2020,
            venue="期刊",
            doi=None,
        ),
    )
print(pid)
'''


def call(url, token=None, data=None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    request = Request(
        url,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
    )
    with urlopen(request) as response:
        return json.load(response)


def wait_for(check, seconds=15, what="条件", pause=time.sleep):
    # 浏览器内须传入 page.wait_for_timeout，否则请求拦截回调得不到调度。
    deadline = time.time() + seconds
    while time.time() < deadline:
        if check():
            return
        pause(0.1)
    raise AssertionError(f"等待超时：{what}")


def remove(path):
    # 服务退出后数据库句柄释放略有延迟，重试几次，仍失败则明确提示而不静默残留。
    for _ in range(40):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return
        time.sleep(0.25)
    print("临时目录未能删除，请手动清理：", path)


def verify(page, api, token, project, key, pid):
    page.set_default_timeout(30000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    writing = f"/manuscripts/{key}/writing"
    held, seen, holding = [], [], [False]

    def forward(route):
        result = route.fetch(url=route.request.url.replace(WEB, api, 1))
        route.fulfill(response=result)

    def handle(route):
        # 扣住正文状态请求，制造刷新后正文尚未加载的窗口。
        if (
            holding[0]
            and route.request.method == "GET"
            and route.request.url.endswith(writing)
            and not held
        ):
            held.append(route)
            return
        forward(route)

    def record(request):
        # 浏览器看到的地址仍是前端源站，转发只在拦截层进行。
        if request.url.startswith(WEB + "/api/"):
            seen.append((request.method, request.url.removeprefix(WEB)))

    def without_fix(route):
        # 对照用：从开发服务返回的模块里删掉保存前确认正文的那一行。
        if "type=" in route.request.url:
            return route.continue_()  # 样式等子请求不含脚本
        response = route.fetch()
        line = "if (!hasBody.value && await bodyExists(id)) hasBody.value = true;"
        body = response.text()
        assert line in body, "未找到修复代码，请核对前端服务是否为最新源码"
        route.fulfill(response=response, body=body.replace(line, ""))

    page.on("request", record)
    saved = []
    page.on(
        "response",
        lambda r: saved.append((r.request.method, r.status))
        if r.request.method == "PATCH" and r.url.endswith(f"/manuscripts/{key}")
        else None,
    )
    page.goto(WEB + "/login")
    page.evaluate("token=>sessionStorage.setItem('session',token)", token)
    page.route("**/api/**", handle)
    if os.getenv("WITHOUT_FIX") == "1":
        page.route("**/src/features/Writing.vue*", without_fix)
    page.goto(WEB + "/projects/" + project)
    page.get_by_text("文稿与材料", exact=True).click()
    save = page.get_by_role("button", name="保存设置", exact=True)
    mode = page.locator('input[name="writing-mode"][value="empirical"]')
    expect(save).to_be_enabled()
    expect(mode).to_be_enabled()

    holding[0] = True
    seen.clear()
    page.reload()
    wait_for(
        lambda: held, what="刷新后应发出正文状态请求", pause=page.wait_for_timeout
    )
    expect(save).to_be_enabled()

    def body_requests():
        return [url for method, url in seen if method == "GET" and url.endswith(writing)]

    with page.expect_response(
        lambda r: r.request.method == "PATCH" and r.url.endswith(f"/manuscripts/{key}"),
        timeout=30000,
    ) as sent:
        save.click()
        # 首个状态请求仍被扣住，保存前应先向服务端另行确认正文。
        try:
            wait_for(
                lambda: len(body_requests()) >= 2,
                what="保存前应先向服务端确认正文",
                pause=page.wait_for_timeout,
            )
        except AssertionError as error:
            raise AssertionError(f"{error}；已观察到的保存请求：{saved}") from None
        assert len(held) == 1, "首个正文状态请求应仍在扣留中"
        forward(held.pop())
    response = sent.value
    order = [
        "writing" if method == "GET" and url.endswith(writing) else method
        for method, url in seen
    ]
    asked = [i for i, item in enumerate(order) if item == "writing"]
    assert asked[1] < order.index("PATCH"), "确认正文应先于提交保存"
    papers = response.request.post_data_json["papers"]
    assert response.status == 200, (response.status, response.text())
    assert papers == [pid], papers
    expect(page.get_by_text("文稿设置已保存", exact=True)).to_be_visible()
    expect(mode).to_be_disabled()
    assert not errors, errors
    print("Settings save passed: body confirmed before saving, papers kept:", papers)


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="thesis-settings-"))
    env = dict(
        os.environ,
        DATABASE_URL="sqlite:///" + (tmp / "ui.db").as_posix(),
        JWT_SIGNING_KEY=secrets.token_urlsafe(48),
        FILE_ROOT=str(tmp / "files"),
    )
    process = log = None
    try:
        subprocess.run(
            [PYTHON, "-m", "alembic", "upgrade", "head"],
            cwd=BACKEND,
            env=env,
            check=True,
            capture_output=True,
        )
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        api = f"http://127.0.0.1:{port}"
        log = open(tmp / "api.log", "w", encoding="utf-8")
        process = subprocess.Popen(
            [
                PYTHON,
                "-m",
                "uvicorn",
                "app.main:app",
                "--port",
                str(port),
                "--log-level",
                "warning",
            ],
            cwd=BACKEND,
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
        )

        def ready():
            if process.poll() is not None:
                raise RuntimeError("测试 API 启动失败")
            try:
                with urlopen(api + "/health", timeout=0.5) as response:
                    return response.status == 200
            except OSError:
                return False

        wait_for(ready, 30)
        base = api + "/api/v1"
        password = uuid4().hex[:16]
        token = call(
            base + "/auth/register",
            data={
                "username": "sv" + uuid4().hex[:10],
                "password": password,
                "confirm_password": password,
            },
        )["access_token"]
        project = call(base + "/projects", token, {"title": "保存设置回归"})["id"]
        key = call(
            base + f"/projects/{project}/manuscripts",
            token,
            {"title": "归档论文稿", "kind": "empirical", "language": "zh"},
        )["id"]
        seed = tmp / "seed.py"
        seed.write_text(SEED, encoding="utf-8")
        result = subprocess.run(
            [PYTHON, str(seed), key],
            cwd=BACKEND,
            env=dict(env, PYTHONPATH=str(BACKEND), PYTHONIOENCODING="utf-8"),
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        pid = result.stdout.strip().splitlines()[-1]
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome")
            page = browser.new_page(viewport={"width": 1440, "height": 960})
            try:
                verify(page, api, token, project, key, pid)
            except BaseException:
                # 失败时给出接口日志，便于区分脚本问题与服务问题。
                log.flush()
                print(
                    "API 日志尾部：\n"
                    + (tmp / "api.log").read_text(encoding="utf-8", errors="replace")[
                        -1500:
                    ]
                )
                raise
            finally:
                # 断言失败时可能仍有被扣住的请求，先停止拦截再关闭浏览器。
                page.unroute_all(behavior="ignoreErrors")
                browser.close()
    finally:
        if process is not None:
            process.terminate()
            process.wait(timeout=10)
        if log is not None:
            log.close()
        remove(tmp)
