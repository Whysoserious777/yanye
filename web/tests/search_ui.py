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
        "jobs":{"items":[],"unread":0},
        "me/mineru":{},
        "models": settings,
        "models/discover": {"models":["mock"]},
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
        if path in ("models/discover", "models/test/test", "search/screen", "search/expand"):
            assert secret == "mock-credential"
        else:
            assert secret is None
        route.fulfill(json=fixtures[path])

    page.route("**/api/v1/**", mock)
    page.evaluate("sessionStorage.setItem('session','mock')")
    page.goto(base + "/settings")

    def click(text):
        page.get_by_role("button", name=text, exact=True).first.click()

    click("新建配置")
    dialog = page.get_by_role("dialog")
    dialog.locator("select").first.select_option("custom")
    dialog.get_by_label("服务地址").fill("https://example.org/v1")
    dialog.get_by_label("API Key").fill("mock-credential")
    expect(dialog.get_by_label("选择模型")).to_have_count(0)
    click("连接")
    dialog.get_by_label("选择模型").select_option("mock")
    dialog.get_by_label("服务地址").fill("https://example.org/v2")
    expect(dialog.get_by_label("API Key")).to_have_value("")
    expect(dialog.get_by_label("选择模型")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    click("填写 API Key")
    page.get_by_label("API Key").fill("mock-credential")
    click("连接")
    click("验证并保存")
    expect(page.get_by_role("button", name="更换 API Key", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_role("button", name="更换 API Key", exact=True)).to_be_visible()
    click("测试连接")
    click("确认测试")
    toast = page.get_by_text("测试已通过", exact=True)
    expect(toast).to_be_visible()
    expect(toast).to_be_hidden(timeout=5000)
    card = page.locator("main.preferences article")
    expect(card).not_to_contain_text("https://")
    expect(card).not_to_contain_text("已保存 API Key")
    for width in (934, 375, 1340):
        page.set_viewport_size({"width":width,"height":974})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        buttons = card.locator(".key-actions button")
        boxes = [b.bounding_box() for b in buttons.all()]
        assert boxes[2]["y"] == boxes[3]["y"]
        if width == 934:
            left = card.locator(".profile-info").bounding_box()
            right = card.locator(".key-actions").bounding_box()
            assert abs(left["y"] + left["height"] - right["y"] - right["height"]) < 1
            heading = page.locator(".settings-grid > section > .heading").bounding_box()
            assert abs(card.bounding_box()["y"] - heading["y"] - heading["height"] - 12) < 1
            print("934px card height",card.bounding_box()["height"])
            assert card.bounding_box()["height"] < 100
        for i in (2,3):
            icon = buttons.nth(i).locator("svg").bounding_box()
            assert abs(icon["y"]+icon["height"]/2-boxes[i]["y"]-boxes[i]["height"]/2)<1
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
    # 延迟预览，确保切走再回来也不会自动发起付费调用。
    held = []
    page.route("**/api/v1/search/preview", lambda route: held.append(route))
    click("智能检索")
    page.get_by_label("研究问题").fill("延迟返回")
    with page.expect_request("**/api/v1/search/preview"):
        click("扩词并搜索")
    click("模型设置")
    click("返回论文检索")
    expect(page.get_by_label("研究问题")).to_be_visible()
    held.pop().fulfill(json={**fixtures["search/preview"], "requires_confirmation": False})
    expect(page.get_by_role("button", name="扩词并搜索")).to_be_enabled()
    assert calls.count("search/expand") == 1
    # 已发出的调用应在缓存页面中完成。
    page.unroute("**/api/v1/search/preview")
    page.route("**/api/v1/search/expand", lambda route: held.append(route))
    click("扩词并搜索")
    with page.expect_request("**/api/v1/search/expand"):
        click("确认调用")
    click("模型设置")
    expect(page.get_by_text("调用偏好")).to_be_visible()
    with page.expect_request("**/api/v1/search"):
        held.pop().fulfill(json={**fixtures["search/expand"], "query": "cached"})
    click("返回论文检索")
    expect(page.get_by_label("检索关键词")).to_have_value("cached")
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
