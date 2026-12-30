"""只在本机独立验收服务运行，会保留测试账号和模拟任务。"""

from uuid import uuid4
from playwright.sync_api import sync_playwright, expect


def smoke(page):
    base = "http://127.0.0.1:15331"
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    password = uuid4().hex[:16]
    res = page.request.post(
        base + "/api/v1/auth/register",
        data={
            "username": "job" + uuid4().hex[:10],
            "password": password,
            "confirm_password": password,
        },
    )
    assert res.ok, res.status
    page.goto(base + "/login")
    page.evaluate(
        "token=>sessionStorage.setItem('session', token)", res.json()["access_token"]
    )
    page.goto(base + "/tasks")

    def start(kind):
        page.get_by_label("模拟场景").select_option(kind)
        page.get_by_text("运行模拟任务").click()

    def visible(label):
        expect(
            page.locator("article").first.get_by_text(label, exact=True).first
        ).to_be_visible(timeout=12000)

    start("confirm")
    visible("待确认")
    page.reload()
    visible("待确认")
    page.get_by_text("详情").first.click()
    expect(page.get_by_text("准备材料", exact=False).first).to_be_visible()
    page.get_by_text("继续", exact=True).click()
    visible("已完成")
    start("unknown")
    visible("失败")
    page.once("dialog", lambda d: d.dismiss())
    page.get_by_text("重试", exact=True).click()
    visible("失败")
    page.once("dialog", lambda d: d.accept())
    page.get_by_text("重试", exact=True).click()
    visible("已完成")
    page.set_viewport_size({"width": 375, "height": 810})
    start("confirm")
    visible("待确认")
    page.once("dialog", lambda d: d.accept())
    page.get_by_text("取消", exact=True).first.click()
    visible("已取消")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        smoke(browser.new_page())
        browser.close()
