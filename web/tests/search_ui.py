"""运行 npm run build 后，使用安装了 Playwright 的 Python 执行本文件。仅访问本机。"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / "dist"


class Static(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def do_GET(self):
        if self.path in ("/demo/search", "/demo/settings", "/settings", "/search"):
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, *args):
        pass


def smoke(page, base):
    errors = []
    calls = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_default_timeout(3500)
    page.goto(base + "/demo/search")
    expect(page.locator("article")).to_have_count(4)
    page.screenshot(path=str(DIST / "demo-search.png"))
    page.set_viewport_size({"width": 375, "height": 812})
    page.screenshot(path=str(DIST / "demo-mobile.png"))
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.goto(base + "/demo/settings")
    expect(page.get_by_text("调用偏好")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1340, "height": 900})
    page.screenshot(path=str(DIST / "demo-settings.png"))
    profile = {
        "id": "test",
        "name": "研究",
        "provider": "custom",
        "model": "mock",
        "base_url": "https://example.org/v1",
        "tested": True,
        "revision": 1,
    }
    settings = {
        "items": [profile],
        "main_profile_id": "test",
        "bindings": {},
        "fee_mode": "custom",
        "threshold": 10,
    }
    hits = [
        {
            "title": "示例论文",
            "authors": ["李林"],
            "year": 2024,
            "source": "openalex",
            "source_id": "test",
            "links": [],
            "ticket": "x",
            "citation_count": 0,
        }
    ]
    fixtures = {
        "me": {
            "id": "test",
            "username": "测试",
            "used_bytes": 0,
            "limit_bytes": 500000000,
        },
        "models": settings,
        "models/test/test": profile,
        "models/settings": settings,
        "papers": {"items": []},
        "projects": {"items": []},
        "search": {
            "items": hits,
            "statuses": [
                {"source": "openalex", "status": "ok", "count": 1},
                {"source": "arxiv", "status": "timeout", "message": "来源超时"},
            ],
        },
        "search/preview": {
            "preview_id": "1",
            "input_tokens": 20,
            "output_tokens": 10,
            "estimated_tokens": 30,
            "requires_confirmation": True,
        },
        "search/screen": {
            "items": [{"index": 0, "relevance": "高", "reason": "测试判断"}]
        },
        "search/expand": {
            "query": "example",
            "year_range": [2020, None],
            "language": "en",
        },
    }

    def mock(route):
        path = urlparse(route.request.url).path.split("/api/v1/")[1]
        calls.append(path)
        secret = route.request.headers.get("x-model-key")
        if path in ("models/test/test", "search/screen", "search/expand"):
            assert secret == "mock-credential"
        else:
            assert secret is None
        route.fulfill(json=fixtures[path])

    page.route("**/api/v1/**", mock)
    page.evaluate("sessionStorage.setItem('session','mock')")
    page.goto(base + "/settings")

    def click(text):
        page.get_by_role("button", name=text, exact=True).first.click()

    click("设置密钥")
    page.get_by_label("API Key").fill("mock-credential")
    page.get_by_placeholder("至少 10 个字符").fill("test-passphrase")
    click("加密保存并解锁")
    click("测试连接")
    click("确认测试")
    expect(page.get_by_text("连接成功", exact=False)).to_be_visible()
    page.reload()
    click("解锁")
    page.get_by_placeholder("至少 10 个字符").fill("test-passphrase")
    page.get_by_role("dialog").get_by_role("button", name="解锁", exact=True).click()
    expect(page.get_by_text("已解锁", exact=True)).to_be_visible()
    click("返回论文检索")
    page.get_by_label("检索关键词").fill("test")
    click("搜索")
    expect(page.locator("article")).to_have_count(1)
    expect(page.get_by_text("arXiv 来源超时")).to_be_visible()
    page.get_by_label("勾选 示例论文").check()
    click("AI 智能筛选")
    click("开始筛选")
    page.get_by_role("dialog").get_by_role("button", name="取消").click()
    assert "search/screen" not in calls
    click("AI 智能筛选")
    click("开始筛选")
    click("确认调用")
    expect(page.get_by_text("测试判断", exact=False)).to_be_visible()
    assert calls.count("search/screen") == 1
    click("智能检索")
    page.get_by_label("研究问题").fill("研究问题")
    click("扩词并搜索")
    click("确认调用")
    expect(page.get_by_label("检索关键词")).to_have_value("example")
    click("重新搜索")
    expect(page.locator("article")).to_have_count(1)
    assert calls.count("search/expand") == 1 and calls.count("search") == 3
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Static) as http, sync_playwright() as pw:
        Thread(target=http.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(channel="chrome")
        try:
            smoke(
                browser.new_page(viewport={"width": 1340, "height": 900}),
                f"http://127.0.0.1:{http.server_port}",
            )
        finally:
            browser.close()
            http.shutdown()
