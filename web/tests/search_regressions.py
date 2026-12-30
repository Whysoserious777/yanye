"""检索与模型设置的浏览器回归：空结果提示、付费结果保留、编辑与删除。"""
import asyncio
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import parse_qs, urlparse

from playwright.async_api import async_playwright, expect

DIST = Path(__file__).resolve().parents[1] / "dist"


class Static(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(DIST), **kwargs)

    def do_GET(self):
        if self.path in ("/login", "/search", "/settings"):
            self.path = "/index.html"
        super().do_GET()

    def log_message(self, *args):
        pass


def account():
    return {
        "id": "test",
        "username": "测试",
        "used_bytes": 0,
        "limit_bytes": 500000000,
        "max_file_bytes": 30000000,
    }


def profile(pid, name, model, tested=True, revision=1):
    return {
        "id": pid,
        "name": name,
        "provider": "custom",
        "model": model,
        "base_url": "https://example.org/v1",
        "tested": tested,
        "revision": revision,
    }


def settings(items=None, main=None):
    return {
        "items": items or [],
        "main_profile_id": main,
        "bindings": {},
        "fee_mode": "default",
        "threshold": 50000,
    }


async def open_page(browser, base):
    page = await browser.new_page(viewport={"width": 1340, "height": 900})
    page.set_default_timeout(6000)
    await page.goto(base + "/login")
    await page.evaluate("sessionStorage.setItem('session', 'mock')")
    return page


def hit():
    return {
        "title": "示例论文",
        "authors": ["李林"],
        "year": 2024,
        "source": "openalex",
        "source_id": "test",
        "links": [],
        "ticket": "x",
        "citation_count": 0,
    }


async def paid_result_survives_navigation(browser, base):
    screen_started = asyncio.Event()
    release_screen = asyncio.Event()
    screen_fulfilled = asyncio.Event()
    calls = []
    profile_data = profile("p1", "研究", "mock")
    settings_data = settings([profile_data], main="p1")
    fixtures = {
        "me": account(),
        "papers": {"items": [], "next_cursor": None},
        "projects": {"items": [], "next_cursor": None},
        "models": settings_data,
        "models/discover":{"models":["mock"]},
        "models/p1/test":profile_data,
        "search": {
            "request_id": "r",
            "items": [hit()],
            "statuses": [
                {"source": "openalex", "status": "ok", "count": 1, "message": ""},
                {"source": "arxiv", "status": "ok", "count": 0, "message": ""},
            ],
        },
        "search/preview": {
            "preview_id": "preview",
            "input_tokens": 20,
            "output_tokens": 10,
            "estimated_tokens": 30,
            "requires_confirmation": False,
        },
    }

    async def mock(route):
        path = urlparse(route.request.url).path.split("/api/v1/")[-1]
        calls.append(path)
        if path == "search/screen":
            screen_started.set()
            await release_screen.wait()
            await route.fulfill(json={"items": [{"index": 0, "relevance": "高", "reason": "测试判断"}]})
            screen_fulfilled.set()
            return
        if path in fixtures:
            await route.fulfill(json=fixtures[path])
        else:
            await route.fulfill(status=404, json={"message": "unexpected " + path})

    page = await open_page(browser, base)
    await page.route("**/api/v1/**", mock)
    await page.goto(base + "/settings")
    await page.get_by_role("button", name="填写 API Key", exact=True).click()
    await page.get_by_label("API Key").fill("mock-credential")
    await page.get_by_role("button", name="连接", exact=True).click()
    await page.get_by_role("button", name="验证并保存", exact=True).click()
    await expect(page.get_by_role("button", name="更换 API Key", exact=True)).to_be_visible()
    await page.locator("aside button.nav").filter(has_text="论文检索").click()
    await page.get_by_label("检索关键词").fill("test")
    await page.get_by_role("button", name="搜索", exact=True).click()
    await expect(page.locator(".discover article")).to_have_count(1)
    await page.get_by_role("button", name="AI 智能筛选", exact=True).click()
    await page.get_by_role("button", name="开始筛选", exact=True).click()
    await asyncio.wait_for(screen_started.wait(), timeout=3)

    await page.locator("aside button.nav").filter(has_text="模型设置").click()
    await expect(page.locator("main.preferences")).to_be_visible()
    release_screen.set()
    await asyncio.wait_for(screen_fulfilled.wait(), timeout=3)
    await asyncio.sleep(0.1)
    await page.locator("aside button.nav").filter(has_text="论文检索").click()
    await expect(page.get_by_text("测试判断", exact=False)).to_be_visible()
    await expect(page.get_by_text("本次已分析 1 篇", exact=False)).to_be_visible()
    assert calls.count("search/screen") == 1
    await page.close()


async def incomplete_search_has_clear_message(browser, base):
    fixtures = {
        "me": account(),
        "papers": {"items": [], "next_cursor": None},
        "projects": {"items": [], "next_cursor": None},
        "models": settings(),
        "search": {
            "request_id": "r",
            "items": [],
            "statuses": [
                {"source": "openalex", "status": "ok", "count": 0, "message": ""},
                {
                    "source": "arxiv",
                    "status": "timeout",
                    "count": 0,
                    "message": "来源响应超时，请稍后重试",
                },
            ],
        },
    }

    async def mock(route):
        path = urlparse(route.request.url).path.split("/api/v1/")[-1]
        if path in fixtures:
            await route.fulfill(json=fixtures[path])
        else:
            await route.fulfill(status=404, json={"message": "unexpected " + path})

    page = await open_page(browser, base)
    await page.route("**/api/v1/**", mock)
    await page.goto(base + "/search")
    await page.get_by_label("检索关键词").fill("quantum")
    await page.get_by_role("button", name="搜索", exact=True).click()
    await expect(page.locator(".empty strong")).to_have_text(
        "部分来源未完成，当前没有可显示的结果"
    )
    await expect(page.locator(".empty")).to_contain_text("未完成的来源可能还有匹配论文")
    await expect(page.locator(".scope")).to_contain_text("来源响应超时")
    await page.close()


async def model_profile_edit_and_delete(browser, base):
    calls = []
    items = [
        profile("p1", "配置一", "模型一", tested=False),
        profile("p2", "配置二", "模型二"),
    ]
    models_data = settings(items)

    async def mock(route):
        request = route.request
        parsed = urlparse(request.url)
        path = parsed.path.split("/api/v1/")[-1]
        calls.append((request.method, path))
        if request.method == "GET" and path in {
            "me",
            "papers",
            "projects",
            "models",
        }:
            fixtures = {
                "me": account(),
                "papers": {"items": [], "next_cursor": None},
                "projects": {"items": [], "next_cursor": None},
                "models": models_data,
            }
            await route.fulfill(json=fixtures[path])
        elif path == "models/p1/name":
            assert "x-model-key" not in request.headers
            assert request.post_data_json == {"previous_name":"配置一","name":"名称更新","revision":1}
            items[0] = {**items[0], "name":"名称更新"}
            await route.fulfill(json=items[0])
        elif path == "models/discover":
            await route.fulfill(json={"models":["模型一改"]})
        elif request.method == "PATCH" and path == "models/p1":
            body = request.post_data_json
            updated = {
                **items[0],
                "name": body["name"],
                "provider": body["provider"],
                "base_url": body["base_url"],
                "model": body["model"],
                "revision": items[0]["revision"] + 1,
                "tested": False,
            }
            items[0] = updated
            await route.fulfill(json=updated)
        elif request.method == "DELETE" and path == "models/p2":
            assert parse_qs(parsed.query)["revision"] == ["1"]
            await route.fulfill(json={"ok": True})
        else:
            await route.fulfill(status=404, json={"message": "unexpected " + path})

    page = await open_page(browser, base)
    await page.route("**/api/v1/**", mock)
    await page.goto(base + "/settings")
    await expect(page.locator("main.preferences article")).to_have_count(2)

    first = page.locator("main.preferences article").filter(has_text="配置一")
    await first.get_by_role("button", name="编辑", exact=True).click()
    dialog = page.get_by_role("dialog")
    await expect(dialog.get_by_text("编辑配置")).to_be_visible()
    await expect(dialog.get_by_label("配置名称")).to_have_value("配置一")
    for width in (375, 934):
        await page.set_viewport_size({"width":width, "height":800})
        await asyncio.sleep(0.35)
        assert await dialog.evaluate("el=>el.scrollWidth <= el.clientWidth")
        if width == 934:
            fields = await dialog.locator("input, select").evaluate_all("els=>els.map(e=>e.getBoundingClientRect())")
            for a,b in ((0,1),(2,3)):
                assert fields[a]["y"] == fields[b]["y"]
                assert fields[a]["height"] == fields[b]["height"]
    await dialog.get_by_label("配置名称").fill("名称更新")
    await dialog.get_by_role("button", name="保存名称").click()
    await expect(dialog).to_be_hidden()
    assert ("POST","models/discover") not in calls
    await page.locator("article").filter(has_text="名称更新").get_by_role("button",name="编辑").click()
    await dialog.get_by_label("API Key").fill("mock-credential")
    await dialog.get_by_role("button", name="连接", exact=True).click()
    await dialog.get_by_label("配置名称").fill("配置一改")
    await dialog.get_by_label("选择模型").select_option("模型一改")
    await dialog.get_by_role("button", name="验证并保存", exact=True).click()
    await expect(dialog).to_be_hidden()
    await expect(
        page.locator("main.preferences article").filter(has_text="配置一改")
    ).to_be_visible()
    assert ("PATCH", "models/p1") in calls

    second = page.locator("main.preferences article").filter(has_text="配置二")
    page.once("dialog", lambda alert: asyncio.create_task(alert.accept()))
    await second.get_by_role("button", name="删除", exact=True).click()
    await expect(second).to_have_count(0)
    assert ("DELETE", "models/p2") in calls
    assert await page.locator("main.preferences article").count() == 1
    await page.close()


async def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), Static) as http:
        Thread(target=http.serve_forever, daemon=True).start()
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(channel="chrome")
            base = f"http://127.0.0.1:{http.server_port}"
            try:
                await paid_result_survives_navigation(browser, base)
                await incomplete_search_has_clear_message(browser, base)
                await model_profile_edit_and_delete(browser, base)
                print("PASS")
            finally:
                await browser.close()
                http.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
