"""接续模拟模型大纲测试，验证两种屏幕宽度下的讨论和采用。"""

from outline_ui import verify as outline
from playwright.sync_api import expect


def verify(page):
    outline(page)

    def click(text):
        page.get_by_text(text, exact=True).last.click()

    def send(text):
        page.get_by_label("写作问题").fill(text)
        click("发送")

    page.set_viewport_size({"width": 390, "height": 820})
    click("上一步 · 写作设置")
    click("与 AI 讨论方向")
    expect(page.locator(".assistant aside")).not_to_be_visible()
    page.get_by_label("历史对话", exact=True).click()
    expect(page.locator(".assistant aside")).to_be_visible()
    page.get_by_label("历史对话", exact=True).click()
    send("讨论选题")
    click("修改后采用")
    editor = page.locator(".direction-editor textarea")
    expect(editor).to_be_visible()
    assert editor.bounding_box()["height"] >= 250
    click("采用修改")
    expect(page.get_by_label("自定义方向内容")).to_have_value("公开数据与效果比较")
    click("保存设置")
    page.set_viewport_size({"width": 1440, "height": 900})
    click("讨论大纲")
    expect(page.get_by_text("采用此方向", exact=True)).to_be_disabled()
    expect(page.locator('option[value="body"]')).to_be_disabled()
    send("讨论大纲")
    click("采用大纲")
    expect(page.get_by_label("章节标题").first).to_have_value("新背景")
    click("保存大纲")
    page.reload()
    page.locator(".writing-head button").first.click()
    expect(page.get_by_label("自定义方向内容")).to_have_value("公开数据与效果比较")
    expect(page.get_by_text("新版建议", exact=True)).to_be_visible()
    page.get_by_label("新建对话", exact=True).click()
    expect(page.locator(".assistant aside")).to_be_visible()
    click("讨论选题")
    expect(page.get_by_text("新版建议", exact=True)).to_be_visible()
    page.evaluate("window.scrollTo(0,0)")
    page.get_by_label("删除对话", exact=True).first.click()
    expect(page.get_by_text("永久删除", exact=True)).to_be_visible()
    page.get_by_text("取消", exact=True).last.click()
    expect(page.get_by_text("新版建议", exact=True)).to_be_visible()
    page.screenshot(path="../.local/chat-check.png")
    assert page.locator(".assistant footer").evaluate(
        "e=>e.getBoundingClientRect().bottom<=innerHeight"
    )
    send("怎么做呢")
    expect(page.locator(".feed")).to_contain_text("自动接续")
    expect(page.get_by_label("对话模式")).to_have_value("auto")
    page.get_by_label("对话模式").select_option("direction")
    send("停止测试")
    expect(page.locator(".feed")).to_contain_text("可以对比")
    click("停止")
    expect(page.get_by_label("写作问题")).to_be_enabled()
    page.wait_for_timeout(1600)
    page.reload()
    page.locator(".writing-head button").first.click()
    expect(page.get_by_text("新版建议", exact=True)).to_be_visible()
    expect(page.locator(".feed")).not_to_contain_text("停止测试")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
