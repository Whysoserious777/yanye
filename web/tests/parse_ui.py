"""仅配合独立验收库与模拟解析 Worker 运行。"""

from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def smoke(browser):
    base = "http://127.0.0.1:15331"
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.set_content('<p>Introduction</p><p style="break-before:page">Methods</p>')
    pdf = page.pdf()
    password = uuid4().hex[:16]
    res = page.request.post(
        base + "/api/v1/auth/register",
        data={
            "username": "parse" + uuid4().hex[:10],
            "password": password,
            "confirm_password": password,
        },
    )
    assert res.ok
    token = res.json()["access_token"]
    res = page.request.post(
        base + "/api/v1/papers",
        headers={"Authorization": "Bearer " + token},
        multipart={
            "file": {
                "name": "Methods.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf,
            }
        },
    )
    assert res.ok
    page.goto(base + "/login")
    page.evaluate("token=>sessionStorage.setItem('session',token)", token)
    page.goto(base + "/library")
    page.get_by_text("待解析", exact=True).first.click()
    button = page.get_by_role("button", name="解析", exact=True)
    button.click()
    page.get_by_text("暂不解析").click()
    button.click()
    page.get_by_role("checkbox").last.check()
    page.get_by_text("同意并解析").click()
    expect(page.get_by_role("button", name="解析完成")).to_be_disabled(timeout=20000)
    expect(page.get_by_text("双栏正文")).to_have_count(0)
    expect(page.locator(".outline-panel")).to_have_count(0)
    page.get_by_role("button", name="关闭阅读").click()
    expect(page.get_by_text("已解析", exact=True)).to_be_visible()
    page.reload()
    page.get_by_text("已解析", exact=True).first.click()
    expect(page.get_by_role("button", name="解析完成")).to_be_disabled()
    number = page.get_by_role("textbox", name="页码")
    for width in [1280, 375]:
        page.set_viewport_size({"width": width, "height": 812})
        expect(page.locator(".sheet").first.locator("canvas")).to_be_visible()
        number.fill("2")
        number.press("Enter")
        expect(page.locator(".sheet").last.locator("canvas")).to_be_in_viewport()
        expect(number).to_have_value("2")
        number.fill("999")
        number.press("Enter")
        expect(number).to_have_value("2")
        page.get_by_role("button", name="上一页").click()
        expect(number).to_have_value("1")
        page.locator(".viewer").hover()
        page.mouse.wheel(0, 2000)
        expect(number).to_have_value("2")
        page.get_by_role("button", name="放大").click()
        expect(number).to_have_value("2")
        page.get_by_role("button", name="缩小").click()
        page.locator(".viewer").hover()
        page.mouse.wheel(0, -2000)
        expect(number).to_have_value("1")
        page.get_by_role("button", name="下一页").click()
        expect(number).to_have_value("2")
        page.get_by_role("button", name="上一页").click()
        assert page.locator(".reader header").evaluate("el=>el.scrollWidth<=el.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.get_by_role("button",name="关闭阅读").click()
    page.set_viewport_size({"width":1280,"height":850})
    page.get_by_role("button",name="论文操作").first.click()
    expect(page.get_by_text("历史版本",exact=True)).to_have_count(0)
    expect(page.get_by_text("补传 PDF",exact=True)).to_have_count(0)
    doc = browser.new_page()
    doc.set_content("""<title>Study of Polar Seas</title><h1>Study of Polar Seas</h1>
    <p>Authors: Jane Doe</p><p>Published online: June 12, 2022</p>
    <p>DOI: 10.1234/ice.456</p><p>Journal: Ocean Research</p>
    <p>Abstract: A detailed survey of ice formation in polar seas.</p>
    <p>Keywords: ice</p>""")
    example = doc.pdf()
    doc.close()
    page.get_by_role("button",name="上传 PDF").click()
    chooser=page.locator("input[type=file]")
    chooser.set_input_files({"name":"test.pdf","mimeType":"application/pdf","buffer":example})
    form=page.locator("form.fields")
    expect(form.get_by_label("年份")).to_have_value("2022",timeout=12000)
    expect(form.get_by_label("论文标题")).to_have_value("Study of Polar Seas")
    expect(form.get_by_label("作者")).to_have_value("Jane Doe")
    expect(form.get_by_label("DOI")).to_have_value("10.1234/ice.456")
    expect(form.get_by_label("期刊或会议")).to_have_value("Ocean Research")
    expect(form.get_by_label("摘要")).to_have_value("A detailed survey of ice formation in polar seas.")
    form.get_by_label("作者").fill("Manual")
    chooser.set_input_files({"name":"blank.pdf","mimeType":"application/pdf","buffer":pdf})
    expect(form.get_by_role("button",name="确认保存")).to_be_enabled()
    expect(form.get_by_label("年份")).to_have_value("")
    expect(form.get_by_label("作者")).to_have_value("Manual")
    chooser.set_input_files({"name":"test.pdf","mimeType":"application/pdf","buffer":example})
    expect(form.get_by_label("年份")).to_have_value("2022")
    form.get_by_role("button",name="确认保存").click()
    expect(page.get_by_text("待解析",exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_text("Manual",exact=False).first).to_be_visible()
    row = page.locator(".line.row").filter(has_text="已解析")
    row.get_by_role("button", name="论文操作").click()
    row.get_by_text("删除论文", exact=True).click()
    dialog=page.get_by_role("dialog",name="删除论文？")
    dialog.get_by_text("取消", exact=True).click()
    expect(row).to_have_count(1)
    row.get_by_role("button", name="论文操作").click()
    row.get_by_text("删除论文", exact=True).click()
    dialog.get_by_text("确认删除",exact=True).click()
    expect(row).to_have_count(0)
    page.reload()
    expect(page.get_by_text("待解析",exact=True)).to_be_visible()
    expect(row).to_have_count(0)
    page.goto(base + "/settings")
    page.get_by_text("撤销 MinerU 授权").click()
    expect(page.get_by_text("撤销 MinerU 授权")).to_have_count(0)
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        smoke(pw.chromium.launch(channel="chrome"))
