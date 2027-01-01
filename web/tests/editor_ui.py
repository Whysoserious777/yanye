"""在独立前端开发服务上，用模拟接口验证正文编辑和版本展示。"""
from playwright.sync_api import expect,sync_playwright


def smoke(page):
    errors=[]
    page.on("pageerror",lambda exc: errors.append(str(exc)))
    page.on("response",lambda r: print(r.status,r.url) if r.status>=400 else None)
    page.on("console",lambda m: print(m.text[:260]) if m.type in ("error","warning") else None)
    page.on("pageerror",lambda exc:print(str(exc)[:200]))
    page.set_default_timeout(6000)
    state={"version":1,"blocks":[{"title":"实验","text":"原文[2][1][2]","edited":False}],"job":{"state":"succeeded","completed":1,"total":1,"targets":[],"counts":[45]}}
    meta={"papers":["a","b"],"style":"ieee","references":{k:{"title":k+"标题","author":"作者","year":2020} for k in ("a","b")},"figures":[]}
    row={"id":"history","name":"手动保存","version":1,"kind":"named","created_at":"2026-10-01T12:00:00Z"}
    def request(route):
        r=route.request
        if r.url.endswith("/writing"):
            route.fulfill(json=state)
        elif r.url.endswith("/editor"):
            route.fulfill(json=dict(meta,version=state["version"]))
        elif r.url.endswith("/abstracts"):
            assert r.headers["if-match"]==str(state["version"])
            meta["front_matter"]=r.post_data_json
            state["version"]+=1
            route.fulfill(json={"version":state["version"]})
        elif r.url.endswith("/chapters/1"):
            assert r.headers["if-match"]==str(state["version"])
            data=r.post_data_json
            state["version"]+=1
            state["blocks"]=[dict(data,text=data["nodes"][0]["text"],edited=True)]
            route.fulfill(json={"version":state["version"]})
        elif r.url.endswith("/revisions"):
            route.fulfill(json=[row])
        elif r.url.endswith("/history"):
            route.fulfill(json=dict(row,**meta,blocks=state["blocks"],title="整篇论文"))
        else:
            route.abort()
    page.route("**/api/v1/**",request)
    page.route("**/editor-smoke",lambda r:r.fulfill(content_type="text/html",body='<!doctype html><meta name="viewport" content="width=device-width"><div id="root"></div>'))
    page.goto("http://127.0.0.1:15173/editor-smoke")
    page.evaluate(r"""async()=>{
    const source=await (await fetch('/src/features/WritingBody.vue?import')).text()
    const {createApp,ref,h}=await import(source.match(/["'](\/node_modules\/.vite\/deps\/vue\.js[^"']*)["']/)[1])
    const {default:Body}=await import('/src/features/WritingBody.vue?import')
    const {default:Element}=await import('/node_modules/.vite/deps/element-plus.js')
    await import('/node_modules/element-plus/dist/index.css?import')
    let version=ref(1)
    createApp({render(){return h(Body,{id:'abc',user:'test',version:version.value,language:'zh',chapters:[{title:'实验'}],dirty:false,ready:true,onRefresh:()=>version.value++})}}).use(Element).mount('#root')
    }""")
    expect(page.locator(".reading")).to_contain_text("原文[1][2][1]")
    page.get_by_text("编辑本章",exact=True).click()
    field=page.get_by_label("本章正文")
    field.fill("手动[1][2][1]")
    expect(page.get_by_text("草稿已自动保存")).to_be_visible()
    page.get_by_label("在下方插入").select_option("formula")
    page.get_by_label("公式",exact=True).fill("x=1")
    page.get_by_text("保存本章",exact=True).click()
    expect(page.locator(".reading .katex")).to_be_visible()
    assert state["version"]==3
    page.get_by_role("button",name="摘要与关键词",exact=True).click()
    page.get_by_label("中文摘要").fill("摘要示例")
    page.get_by_label("Keywords",exact=True).fill("alpha; beta")
    page.get_by_role("button",name="保存到文稿").click()
    expect(page.get_by_text("已保存，导出前请核对与正文是否一致")).to_be_visible()
    assert state["version"]==4 and meta["front_matter"]["zh"]=="摘要示例"
    page.get_by_text("历史与预览").click()
    page.get_by_text("手动保存",exact=False).first.click()
    expect(page.get_by_text("整篇论文",exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors,errors


if __name__=="__main__":
    with sync_playwright() as p:
        browser=p.chromium.launch(channel="chrome")
        for width in (1280,390):
            smoke(browser.new_page(viewport={"width":width,"height":850}))
        browser.close()
        print("PASS")
