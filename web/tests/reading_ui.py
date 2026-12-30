"""阅读助手页面验收：需 15331 独立服务；模型与阅读接口使用页面内模拟响应。"""

import json
import os
import re
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright


def smoke(browser):
    base = "http://127.0.0.1:15331"
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    shots = os.environ.get("READING_UI_SHOTS")

    def shot(name):
        if shots:
            page.screenshot(path=f"{shots}-{name}.png")

    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    maker = browser.new_page()
    maker.set_content(
        """<style>body{font-size:18px;padding:40px;line-height:1.9}</style>
        <h1>Reading Assistant</h1>
        <p>Federated learning protects gradients.</p>
        <p>Second paragraph for selection and highlight checks.</p>
        <p style="break-before:page">Methods and results are described here.</p>"""
    )
    pdf = maker.pdf()
    maker.close()
    password = uuid4().hex[:16]
    res = page.request.post(
        base + "/api/v1/auth/register",
        data={
            "username": "read" + uuid4().hex[:10],
            "password": password,
            "confirm_password": password,
        },
    )
    assert res.ok, res.text()
    token = res.json()["access_token"]
    auth = {"Authorization": "Bearer " + token}
    res = page.request.post(
        base + "/api/v1/papers",
        headers=auth,
        multipart={
            "file": {
                "name": "Reading.pdf",
                "mimeType": "application/pdf",
                "buffer": pdf,
            }
        },
    )
    assert res.ok, res.text()
    vid = res.json()["current_version_id"]
    profile = {
        "id": str(uuid4()),
        "name": "模拟阅读模型",
        "provider": "openai",
        "base_url": "https://api.openai.com/v1",
        "model": "mock-reading",
        "revision": 1,
        "tested": True,
    }
    summary_evidence = {
        "id": str(uuid4()),
        "ref": 1,
        "page_no": 1,
        "paragraph_ordinal": 1,
        "section": "摘要",
        "quote": "Federated learning protects gradients.",
        "bbox": [40, 100, 520, 170],
        "start_char": 0,
        "end_char": 38,
    }
    fulltext_evidence = [
        {
            "id": str(uuid4()),
            "ref": 1,
            "page_no": 1,
            "paragraph_ordinal": 1,
            "section": "摘要",
            "quote": "Federated learning protects gradients.",
            "bbox": [40, 100, 520, 170],
            "start_char": 0,
            "end_char": 38,
        },
        {
            "id": str(uuid4()),
            "ref": 2,
            "page_no": 2,
            "paragraph_ordinal": 4,
            "section": "方法",
            "quote": "Methods and results are described here.",
            "bbox": [40, 100, 520, 170],
            "start_char": 0,
            "end_char": 40,
        },
    ]
    ask_bodies = []
    summary_posts = []
    mock = {"mode": "success", "summary": None}

    def models(route):
        if route.request.method != "GET":
            route.continue_()
            return
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "items": [profile],
                    "main_profile_id": profile["id"],
                    "bindings": {},
                    "fee_mode": "default",
                    "threshold": 50000,
                }
            ),
        )

    def summary(route):
        if route.request.method == "GET":
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {"summary": mock["summary"], "active": None, "latest": None},
                    ensure_ascii=False,
                ),
            )
            return
        assert route.request.headers.get("x-model-key") == "demo-only-private"
        body = route.request.post_data_json
        summary_posts.append(body)
        if mock["mode"] == "consent" and not body.get("approve_parse"):
            route.fulfill(
                status=409,
                content_type="application/json",
                body=json.dumps(
                    {
                        "code": "CONFIRMATION_REQUIRED",
                        "message": "请确认将此版本的完整 PDF 发送给 MinerU 解析",
                        "details": {},
                        "request_id": "mock",
                    },
                    ensure_ascii=False,
                ),
            )
            return
        if mock["mode"] == "consent":
            assert body.get("approve_parse") is True
            route.fulfill(
                status=202,
                content_type="application/json",
                body=json.dumps(
                    {"operation_id": "op-wait", "state": "waiting_parse", "reused": False}
                ),
            )
            return
        if mock["mode"] == "risk":
            if not body.get("confirm_risk"):
                route.fulfill(
                    status=409,
                    content_type="application/json",
                    body=json.dumps(
                        {
                            "code": "CONFIRM_RISK",
                            "message": "上次总结结果未知，重试可能重复计费，请确认后再试",
                            "details": {},
                            "request_id": "mock",
                        },
                        ensure_ascii=False,
                    ),
                )
                return
            assert body.get("confirm_risk") is True
            route.fulfill(
                status=202,
                content_type="application/json",
                body=json.dumps(
                    {"operation_id": "op-summary", "state": "ready", "reused": False}
                ),
            )
            return
        route.fulfill(
            status=202,
            content_type="application/json",
            body=json.dumps(
                {"operation_id": "op-summary", "state": "ready", "reused": False}
            ),
        )

    def operation(route):
        url = route.request.url
        op_id = re.search(r"/operations/([^/]+)", url).group(1)
        if url.endswith("/cancel"):
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"id": op_id, "state": "cancelled"}),
            )
            return
        if url.endswith("/authorize-models"):
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({"id": "op-summary", "state": "running"}),
            )
            return
        if op_id == "op-wait":
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {
                        "id": "op-wait",
                        "kind": "summary",
                        "state": "waiting_parse",
                        "version_id": vid,
                        "created_at": "2026-12-31T03:00:00Z",
                        "updated_at": "2026-12-31T03:00:00Z",
                        "error_code": None,
                        "error": None,
                        "language": "zh",
                        "parse": {"state": "queued", "error": None},
                        "result": None,
                    }
                ),
            )
            return
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "id": "op-summary",
                    "kind": "summary",
                    "state": "succeeded",
                    "version_id": vid,
                    "created_at": "2026-12-31T03:00:00Z",
                    "updated_at": "2026-12-31T03:00:00Z",
                    "error_code": None,
                    "error": None,
                    "language": "zh",
                    "parse": {"state": "ready", "error": None},
                    "result": {
                        "summary": "本文研究联邦学习。[1]",
                        "language": "zh",
                        "evidence": [summary_evidence],
                    },
                },
                ensure_ascii=False,
            ),
        )

    def ask(route):
        body = route.request.post_data_json
        ask_bodies.append(body)
        if body["mode"] == "fulltext":
            assert "selection" not in body
            route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps(
                    {
                        "answer": "全文指出：联邦学习保护梯度。[1] 方法与结果见第二页。[2]",
                        "sufficient": True,
                        "mode": "fulltext",
                        "language": "zh",
                        "evidence": fulltext_evidence,
                    },
                    ensure_ascii=False,
                ),
            )
            return
        quote = body["selection"]["text"]
        route.fulfill(
            status=200,
            content_type="application/json",
            body=json.dumps(
                {
                    "answer": "选段指出梯度受到保护。[1]",
                    "sufficient": True,
                    "mode": "selection",
                    "language": "zh",
                    "evidence": [
                        {
                            "id": str(uuid4()),
                            "ref": 1,
                            "page_no": 1,
                            "paragraph_ordinal": 1,
                            "section": "摘要",
                            "quote": quote,
                            "bbox": [40, 100, 520, 170],
                            "start_char": 0,
                            "end_char": len(quote),
                        }
                    ],
                },
                ensure_ascii=False,
            ),
        )

    page.route("**/api/v1/models", models)
    page.route(re.compile(r"/api/v1/versions/[^/]+/summary$"), summary)
    page.route(re.compile(r"/api/v1/operations/[^/]+(?:/.*)?$"), operation)
    page.route(re.compile(r"/api/v1/versions/[^/]+/ask$"), ask)
    page.goto(base + "/login")
    page.evaluate("token => sessionStorage.setItem('session', token)", token)
    page.goto(base + "/library")
    page.evaluate(
        """async ({ profile, key }) => {
        const { saveKey } = await import("/src/app/models.ts")
        const me = await (await fetch("/api/v1/me", {
            headers: { Authorization: "Bearer " + sessionStorage.session }
        })).json()
        await saveKey(me.id, profile, key)
        }""",
        {"profile": profile, "key": "demo-only-private"},
    )
    page.locator(".papername").first.click()
    expect(page.locator(".reader")).to_be_visible()
    expect(page.locator(".reader .textLayer span").first).to_be_visible(
        timeout=20000
    )
    expect(
        page.locator(".reader .textLayer").filter(has_text="Federated learning")
    ).to_be_visible()

    qa = page.locator(".el-dialog").filter(has=page.locator("[data-qa-panel]"))

    # 顶部“问答”默认全文模式：没有选段也能直接提问，不发送 selection。
    page.locator(".reader header").get_by_role(
        "button", name="问答", exact=True
    ).click()
    expect(qa).to_be_visible()
    expect(qa.get_by_role("tab", name="全文问答")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(qa.get_by_text("依据已解析全文", exact=True)).to_be_visible()
    expect(qa.locator("textarea")).to_be_enabled()
    qa.locator("textarea").fill("这篇论文的主要结论是什么？")
    qa.get_by_role("button", name="提问", exact=True).click()
    expect(qa).to_contain_text("全文指出", timeout=10000)
    expect(qa).to_contain_text("Methods and results are described here.")
    assert len(ask_bodies) == 1
    assert ask_bodies[0]["mode"] == "fulltext"
    assert ask_bodies[0]["question"] == "这篇论文的主要结论是什么？"
    assert "selection" not in ask_bodies[0]
    shot("qa-fulltext")
    qa.locator(".cite").first.click()
    expect(qa).to_be_hidden()
    expect(page.locator(".reader .evidence-highlight")).to_be_visible()
    shot("qa-fulltext-jump")

    # 拖选文字后出现浮动入口，浮动入口默认选段模式且只发送选段。
    target = (
        page.locator(".reader .textLayer span").filter(has_text="Federated").first
    )
    box = target.bounding_box()
    assert box and box["width"] > 20
    page.mouse.move(box["x"] + 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(
        box["x"] + box["width"] - 3, box["y"] + box["height"] / 2, steps=6
    )
    page.mouse.up()
    floating = page.get_by_role("button", name="就所选内容提问")
    expect(floating).to_be_visible()
    floating.click()
    expect(qa).to_be_visible()
    expect(qa.get_by_role("tab", name="选段问答")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(qa.get_by_text("仅依据选段", exact=True)).to_be_visible()
    expect(qa.get_by_label("已选原文")).to_contain_text("Federated")
    qa.locator("textarea").fill("这段讲了什么？")
    qa.get_by_role("button", name="提问", exact=True).click()
    expect(qa).to_contain_text("选段指出梯度受到保护", timeout=10000)
    expect(qa.locator(".cite").first).to_have_text("[1]")
    assert len(ask_bodies) == 2
    selection_body = ask_bodies[-1]
    assert selection_body["mode"] == "selection"
    assert selection_body["question"] == "这段讲了什么？"
    assert "Federated" in selection_body["selection"]["text"]
    assert "Methods and results" not in selection_body["selection"]["text"]
    shot("qa")
    qa.locator(".cite").first.click()
    expect(qa).to_be_hidden()
    expect(page.locator(".reader .evidence-highlight")).to_be_visible()
    shot("qa-jump")

    # 单篇总结：生成后显示结论与证据，点击引用回到原页并高亮。
    page.get_by_role("button", name="总结", exact=True).click()
    panel = page.locator(".el-dialog").filter(has_text="单篇总结")
    expect(panel).to_be_visible()
    generate = panel.get_by_role("button", name="生成总结", exact=True)
    expect(generate).to_be_enabled(timeout=10000)
    generate.click()
    expect(panel).to_contain_text("本文研究联邦学习。", timeout=10000)
    expect(panel).to_contain_text("Federated learning protects gradients.")
    expect(panel.locator(".cite").first).to_have_text("[1]")
    shot("summary")
    mock["summary"] = {
        "id": "op-summary",
        "created_at": "2026-12-31T03:00:00Z",
        "summary": "本文研究联邦学习。[1]",
        "language": "zh",
        "evidence": [summary_evidence],
    }
    panel.locator(".cite").first.click()
    expect(panel).to_be_hidden()
    expect(page.locator(".reader .evidence-highlight")).to_be_visible()
    shot("summary-jump")

    # 未授权时先确认 MinerU 解析；等待期间显示进度，可取消并保留上次成功总结。
    page.get_by_role("button", name="总结", exact=True).click()
    panel = page.locator(".el-dialog").filter(has_text="单篇总结")
    expect(panel).to_be_visible()
    expect(panel).to_contain_text("本文研究联邦学习。")
    mock["mode"] = "consent"
    panel.get_by_role("button", name="重新生成", exact=True).click()
    consent = page.locator(".el-dialog").filter(has_text="确认解析论文")
    expect(consent).to_be_visible()
    consent.get_by_role("button", name="同意并解析", exact=True).click()
    expect(panel).to_contain_text("正在准备解析论文", timeout=8000)
    cancel = panel.get_by_role("button", name="取消", exact=True)
    expect(cancel).to_be_visible()
    shot("summary-waiting")
    page.once("dialog", lambda dialog: dialog.accept())
    cancel.click()
    expect(panel).to_contain_text("本文研究联邦学习。", timeout=8000)
    expect(panel.get_by_role("button", name="取消", exact=True)).to_have_count(0)
    panel.get_by_role("button", name="关闭", exact=True).click()
    expect(panel).to_be_hidden()

    # 上次结果未知时必须确认风险后重试，确认后的请求在同一执行名额内完成。
    mock["mode"] = "risk"
    page.get_by_role("button", name="总结", exact=True).click()
    panel = page.locator(".el-dialog").filter(has_text="单篇总结")
    expect(panel).to_contain_text("本文研究联邦学习。")
    before = len(summary_posts)
    page.once("dialog", lambda dialog: dialog.accept())
    panel.get_by_role("button", name="重新生成", exact=True).click()
    expect(panel.get_by_role("button", name="重新生成", exact=True)).to_be_visible(
        timeout=10000
    )
    assert len(summary_posts) == before + 2
    assert not summary_posts[before].get("confirm_risk")
    assert summary_posts[before + 1]["confirm_risk"] is True
    panel.get_by_role("button", name="关闭", exact=True).click()
    expect(panel).to_be_hidden()

    # 窄屏下新增按钮不能撑破阅读器头部。
    page.set_viewport_size({"width": 375, "height": 812})
    assert (
        page.locator(".reader header").evaluate(
            "el => el.scrollWidth <= el.clientWidth + 1"
        )
        is True
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    shot("mobile")
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        smoke(pw.chromium.launch(channel="chrome"))
