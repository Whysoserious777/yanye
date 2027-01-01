"""针对本机运行中的 Web 前端，使用独立临时 API 验证浏览器流程。"""

import os
import secrets
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from urllib.request import urlopen

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
PYTHON = BACKEND / ".venv/Scripts/python.exe"
WEB = f"http://127.0.0.1:{int(os.getenv('WEB_PORT', '5173'))}"


def run(api):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.set_default_timeout(12000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # 所有业务请求都转到本次验收进程，不写入开发库。
        def redirect(route):
            result = route.fetch(url=route.request.url.replace(WEB, api, 1))
            if result.status >= 400:
                print(route.request.url, result.status)
            route.fulfill(response=result)

        page.route("**/api/**", redirect)
        page.goto(WEB + "/register")
        name = "页面验收"
        password = secrets.token_urlsafe(12)
        page.locator("input").first.fill(name)
        page.locator("input").nth(1).fill(password)
        page.locator("input").nth(2).fill(password)
        page.get_by_text("注册并登录").click()
        page.wait_for_url("**/library")
        page.locator(".space").wait_for()
        page.locator('[aria-label="新建课题"]').click()
        page.locator(".fields input").first.fill("论文阅读验收")
        page.get_by_text("确认保存").click()
        page.wait_for_url("**/projects/*")
        page.get_by_text("上传 PDF", exact=True).click()
        sample = browser.new_page()
        sample.set_content(
            "<title>浏览器验收</title><h1>PDF reading test</h1><p>Version 1</p>"
        )
        page.locator("input[type=file]").set_input_files(
            {
                "name": "浏览器验收.pdf",
                "mimeType": "application/pdf",
                "buffer": sample.pdf(),
            }
        )
        page.get_by_text("确认保存").click()
        page.locator(".papername").first.click()
        page.wait_for_selector(".reader canvas[style]")
        page.get_by_label("放大", exact=True).click()
        page.get_by_role("button", name="返回，关闭阅读", exact=True).click()
        page.get_by_text("文献对比与创新", exact=True).click()
        page.wait_for_url("**/compare")
        page.locator(".pick input").first.check()
        page.get_by_text("已选 1 篇", exact=False).wait_for()
        assert page.get_by_text("开始对比", exact=True).is_disabled()
        page.locator(".research textarea").first.fill("比较两篇论文的方法")
        page.locator(".research input:not([type=checkbox])").first.fill(
            "方法，是否开源"
        )
        page.get_by_text("对比维度 · 2 / 12").wait_for()
        page.get_by_text("← 课题论文").click()
        page.get_by_label("退出", exact=True).click()
        page.wait_for_url("**/login")
        page.locator("input").first.fill(name)
        page.locator("input").nth(1).fill(password)
        page.locator("form .primary").click()
        page.locator(".papername").first.wait_for()
        assert "浏览器验收" in page.locator(".papername").first.inner_text()
        if os.getenv("LIVE_SEARCH") == "1":
            page.set_default_timeout(65000)
            page.get_by_text("论文检索", exact=True).first.click()
            page.get_by_label("检索关键词").fill("quantum computing")
            page.locator(".querybox button").click()
            record = page.locator(".discover article").filter(has_text="arXiv").first
            record.get_by_text("加入论文库").click()
            record.get_by_text("阅读全文").click()
            page.wait_for_selector(".reader canvas[style]")
            page.get_by_role("button", name="返回，关闭阅读", exact=True).click()
            print("Live search, save and PDF reading passed")
        assert not errors, errors
        print("Browser smoke passed")
        browser.close()


if __name__ == "__main__":
    tmp = Path(tempfile.mkdtemp(prefix="thesis-browser-"))
    env = dict(
        os.environ,
        DATABASE_URL="sqlite:///" + (tmp / "browser.db").as_posix(),
        JWT_SIGNING_KEY=secrets.token_urlsafe(48),
        FILE_ROOT=str(tmp / "files"),
    )
    subprocess.run(
        [PYTHON, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env, check=True
    )
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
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
    )
    try:
        for _ in range(60):
            if process.poll() is not None:
                raise RuntimeError("测试 API 启动失败")
            try:
                with urlopen(url + "/health", timeout=0.5) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            raise RuntimeError("测试 API 未就绪")
        run(url)
    finally:
        process.terminate()
        process.wait(timeout=10)
