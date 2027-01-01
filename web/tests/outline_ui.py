"""配合 outline_api 在独立浏览器上下文运行。"""

from playwright.sync_api import expect
from writing_ui import smoke


def verify(page):
    smoke(page)
    page.locator(".writing nav button").first.click()
    base = "http://127.0.0.1:15173/api/v1"
    auth = {
        "Authorization": "Bearer " + page.evaluate("sessionStorage.getItem('session')")
    }
    user = page.request.get(base + "/me", headers=auth).json()["id"]
    profile = page.request.post(
        base + "/models",
        headers=auth,
        data={
            "name": "模拟写作",
            "model": "mock",
            "provider": "openai",
            "base_url": "https://api.openai.com/v1",
        },
    ).json()
    assert page.request.post(
        base + "/models/" + profile["id"] + "/test",
        headers={**auth, "X-Model-Key": "mock-browser-only"},
        data={"revision": 1},
    ).ok
    assert page.request.put(
        base + "/models/settings",
        headers=auth,
        data={"bindings": {"writing": profile["id"]}},
    ).ok
    page.evaluate(
        """async ([u,p])=>{const m=await import('/src/app/models.ts');await m.saveKey(u,p,'mock-browser-only')}""",
        [user, profile],
    )
    page.get_by_text("重新生成大纲", exact=True).click()
    page.get_by_text("取消", exact=True).last.click()
    expect(page.get_by_label("章节标题").first).to_have_value("实验方法")
    page.get_by_text("重新生成大纲", exact=True).click()
    page.get_by_text("发送并生成", exact=True).last.click()
    expect(page.get_by_label("章节标题").first).to_have_value("模拟引言")
    page.get_by_text("确认大纲", exact=True).click()
    expect(page.get_by_text("大纲已确认", exact=True)).to_be_disabled()
