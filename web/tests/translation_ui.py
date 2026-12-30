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
    headers = {"Authorization": "Bearer " + token, "X-Model-Key": "test-simulated"}
    models = base + "/api/v1/models"
    profile = page.request.post(
        models,
        headers=headers,
        data=dict(
            provider="openai",
            model="mock",
            name="模拟",
            base_url="https://api.openai.com/v1",
        ),
    ).json()
    assert page.request.post(
        models + "/" + profile["id"] + "/test", headers=headers, data={"revision": 1}
    ).ok
    assert page.request.put(
        models + "/settings", headers=headers, data={"main_profile_id": profile["id"]}
    ).ok
    page.evaluate(
        """async p=>{
        const {saveKey}=await import("/src/app/models.ts")
        const me=await (await fetch("/api/v1/me",{headers:{Authorization:"Bearer "+sessionStorage.session}})).json()
        await saveKey(me.id,p,"test-simulated")
    }""",
        profile,
    )
    page.set_default_timeout(8000)
    page.get_by_role("button", name="翻译", exact=True).click()
    page.locator(".limits summary").click()
    expect(page.locator(".limits select")).to_have_count(1)
    expect(page.locator(".limits")).to_contain_text("模型输出上限")
    page.get_by_text("翻译全文", exact=True).click()
    expect(page.locator(".quote")).to_contain_text("预计调用 1 次")
    page.get_by_text("确认翻译", exact=True).click()
    expect(page.locator(".translation-wrap [role=status]")).to_contain_text("正在翻译全文，预计调用 1 次")
    page.goto(base + "/tasks")
    page.get_by_text("查看译文", exact=True).first.click()
    expect(page.locator(".paragraph")).to_have_count(3, timeout=14000)
    expect(page.locator(".sheets article")).to_have_count(2)
    expect(page.locator(".paragraph sup")).to_have_count(3)
    expect(page.locator(".paragraph .katex")).to_have_count(3)
    expect(page.get_by_text("全文翻译完成",exact=True)).to_be_visible()
    assert page.locator(".paragraph .formula").evaluate_all("els=>els.every(el=>getComputedStyle(el).overflow==='visible')")
    page.locator(".sheets").evaluate("e=>e.scrollTop=e.scrollHeight")
    expect(page.get_by_label("译文页码")).to_have_value("2")
    page.get_by_label("译文上一页").click()
    page.get_by_label("译文下一页").click()
    expect(page.get_by_label("译文页码")).to_have_value("2")
    page.get_by_label("译文页码").fill("1")
    page.get_by_label("译文页码").press("Enter")
    expect(page.get_by_label("译文上一页")).to_be_disabled()
    page.get_by_label("放大译文").click()
    expect(page.locator(".pager")).to_contain_text("110%")
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.locator(".translation-wrap").evaluate("e=>e.scrollWidth<=e.clientWidth")
    with page.expect_download() as download:
        page.get_by_text("下载译文 PDF", exact=True).click()
    assert download.value.path().read_bytes().startswith(b"%PDF")
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        smoke(pw.chromium.launch(channel="chrome"))
