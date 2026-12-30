"""组件级验证：需本地 Vite 开发服务，不访问业务 API、不调用模型。"""

from base64 import b64encode

from playwright.sync_api import expect, sync_playwright


def smoke(browser):
    base = "http://127.0.0.1:5173"
    page = browser.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    doc = browser.new_page()
    doc.set_content(
        """<style>body{font-size:18px;padding:40px;line-height:1.8}</style>
        <h1>Reading Assistant</h1>
        <p>Federated learning protects gradients.</p>
        <p>Second paragraph for selection and highlight checks.</p>"""
    )
    pdf = doc.pdf()
    doc.close()
    page.goto(base + "/tests/pdf_layer.html")
    page.evaluate("b64 => window.pdfHarness.load(b64)", b64encode(pdf).decode())
    expect(page.locator(".textLayer span").first).to_be_visible(timeout=10000)
    expect(page.locator(".sheet canvas")).to_be_visible()
    text = page.locator(".textLayer").inner_text()
    assert "Federated learning protects gradients." in text
    assert "Second paragraph" in text
    spans = page.locator(".textLayer span")
    assert spans.count() >= 2
    target = spans.filter(has_text="Federated").first
    box = target.bounding_box()
    assert box and box["width"] > 20 and box["height"] > 5
    # 文字层应覆盖在画布上并大致落在页面范围内。
    sheet = page.locator(".sheet").bounding_box()
    assert sheet
    assert box["x"] >= sheet["x"] - 4
    assert box["x"] + box["width"] <= sheet["x"] + sheet["width"] + 4
    # 用鼠标在透明文字层上拖选，确认真正可复制。
    page.mouse.move(box["x"] + 2, box["y"] + box["height"] / 2)
    page.mouse.down()
    page.mouse.move(
        box["x"] + box["width"] - 3,
        box["y"] + box["height"] / 2,
        steps=6,
    )
    page.mouse.up()
    selected = page.evaluate("() => window.getSelection().toString()")
    assert "Federated" in selected, selected
    # 高亮覆盖层位于页面之上且不影响选择层。
    page.evaluate("() => window.pdfHarness.setHighlight([40, 100, 520, 170])")
    overlay = page.locator(".evidence-highlight")
    expect(overlay).to_be_visible()
    rect = overlay.evaluate("el => el.getBoundingClientRect().toJSON()")
    assert rect["width"] > 100 and rect["height"] > 20
    assert overlay.evaluate("el => getComputedStyle(el).pointerEvents") == "none"
    assert page.evaluate("window.pdfHarness.pages()") == 1
    assert not errors, errors
    print("PASS")


if __name__ == "__main__":
    with sync_playwright() as pw:
        smoke(pw.chromium.launch(channel="chrome"))
