"""在本机隔离服务验证文稿创建、材料确认及版本绑定。"""

from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def smoke(page):
    base = "http://127.0.0.1:15173"
    page.set_default_timeout(8000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    password = uuid4().hex[:16]
    auth = page.request.post(
        base + "/api/v1/auth/register",
        data={
            "username": "wr" + uuid4().hex[:10],
            "password": password,
            "confirm_password": password,
        },
    )
    assert auth.ok
    token = auth.json()["access_token"]
    result = page.request.post(
        base + "/api/v1/projects",
        headers={"Authorization": "Bearer " + token},
        data={"title": "实验验证"},
    )
    assert result.ok
    page.goto(base + "/login")
    page.evaluate("token=>sessionStorage.setItem('session',token)", token)
    page.goto(base + "/projects/" + result.json()["id"])
    page.get_by_text("文稿与材料", exact=True).click()
    page.get_by_label("文稿标题", exact=True).fill("方案验证")
    page.get_by_text("添加材料", exact=True).click()
    page.locator(".writing input[type=file]").set_input_files(
        {
            "name": "结果.csv",
            "mimeType": "text/csv",
            "buffer": "名称,准确率\nA,\nB,0".encode(),
        }
    )
    expect(page.get_by_text("待补充", exact=True)).to_be_visible()
    page.get_by_label("指标列").select_option(label="B · 准确率")
    page.get_by_label("指标名称").fill("准确率")
    page.get_by_label("单位", exact=True).fill("%")
    page.get_by_text("确认表格并保存").click()
    expect(page.locator(".writing .entry").first).to_contain_text("第 2 版")
    page.locator(".writing nav button").first.click()
    page.locator(".binding select").select_option(label="第 2 版")
    expect(page.get_by_text("创建文稿", exact=True)).to_be_disabled()
    page.locator('input[name="writing-mode"][value="empirical"]').check()
    cards = page.locator(".mode-options label")
    assert cards.first.bounding_box()["y"] == cards.last.bounding_box()["y"]
    expect(page.locator(".steps button").nth(1)).to_be_disabled()
    page.reload()
    expect(
        page.locator('input[name="writing-mode"][value="empirical"]')
    ).to_be_checked()
    page.get_by_text("创建文稿", exact=True).click()
    expect(page.get_by_text("保存设置", exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_label("文稿标题", exact=True)).to_have_value("方案验证")
    expect(page.locator(".binding option:checked")).to_have_text("第 2 版")
    page.get_by_label("文稿标题", exact=True).fill("方案验证修订稿")
    page.get_by_text("保存设置", exact=True).click()
    expect(page.locator(".writing .entry").first).to_contain_text("方案验证修订稿")
    page.get_by_text("下一步 · 设计大纲", exact=True).click()
    expect(page.locator(".steps button").last).to_be_disabled()
    expect(page.locator(".settings")).not_to_be_visible()
    for i, title in enumerate(["研究背景", "实验方法"]):
        page.get_by_text("添加章节", exact=True).click()
        page.get_by_label("章节标题").nth(i).fill(title)
        page.get_by_label("写作要点").nth(i).fill("核对数据来源")
    page.get_by_text("课题论文", exact=True).last.click()
    page.get_by_text("文稿与材料", exact=True).click()
    expect(page.get_by_label("章节标题").last).to_have_value("实验方法")
    page.get_by_text("上移", exact=True).last.click()
    page.get_by_text("保存大纲", exact=True).click()
    page.get_by_text("确认大纲", exact=True).click()
    expect(page.get_by_text("大纲已确认", exact=True)).to_be_visible()
    page.get_by_text("下一步 · 撰写正文", exact=True).click()
    page.get_by_label("全文目标", exact=False).fill("2000")
    page.reload()
    expect(page.get_by_label("全文目标", exact=False)).to_have_value("2000")
    page.get_by_text("上一步 · 设计大纲", exact=True).click()
    page.reload()
    expect(page.get_by_label("章节标题").first).to_have_value("实验方法")
    expect(page.get_by_text("大纲已确认", exact=True)).to_be_disabled()
    for width in [1350, 390]:
        page.set_viewport_size({"width": width, "height": 850})
        for i in [0, 1]:
            page.locator(".writing nav button").nth(i).click()
            if i:
                page.locator(".writing .entry").first.click()
                expect(page.get_by_label("指标名称")).to_have_value("准确率")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not errors, errors


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        smoke(browser.new_page())
        browser.close()
        print("PASS")
