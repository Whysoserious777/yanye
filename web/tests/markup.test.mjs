import test from "node:test"
import assert from "node:assert/strict"
import { parseMarkup } from "../src/features/markup.ts"

const text = (value) => ({ tag: "span", text: value })
const math = (value, display = false) => ({
  tag: "span",
  text: value,
  math: true,
  display,
})

test("金额与 $HOME 按纯文本显示", () => {
  assert.deepEqual(parseMarkup("费用为 $5 和 $10。"), [
    text("费用为 $5 和 $10。"),
  ])
  assert.deepEqual(parseMarkup("价格 $5 and $10"), [text("价格 $5 and $10")])
  assert.deepEqual(parseMarkup("运行 $HOME 下的脚本"), [
    text("运行 $HOME 下的脚本"),
  ])
})

test("转义的美元符号不截断公式", () => {
  assert.deepEqual(parseMarkup("公式 $x=\\$5$"), [
    text("公式 "),
    math("x=\\$5"),
  ])
})

test("支持行内、块级与反斜杠公式", () => {
  assert.deepEqual(parseMarkup("$x$ 和 $y$"), [
    math("x"),
    text(" 和 "),
    math("y"),
  ])
  assert.deepEqual(parseMarkup("$$a^2 + b^2$$"), [math("a^2 + b^2", true)])
  assert.deepEqual(parseMarkup("\\(x\\) 与 \\[y\\]"), [
    math("x"),
    text(" 与 "),
    math("y", true),
  ])
})

test("嵌套标签按树解析，未知标签保持纯文本", () => {
  assert.deepEqual(parseMarkup("<sup><i>1</i></sup>"), [
    {
      tag: "sup",
      text: "",
      children: [{ tag: "i", text: "", children: [text("1")] }],
    },
  ])
  assert.deepEqual(parseMarkup("<b>重要 <sup>2</sup></b>"), [
    {
      tag: "b",
      text: "",
      children: [text("重要 "), { tag: "sup", text: "", children: [text("2")] }],
    },
  ])
  assert.deepEqual(parseMarkup("<sup>$x$</sup>"), [
    { tag: "sup", text: "", children: [math("x")] },
  ])
  assert.deepEqual(parseMarkup("<script>alert(1)</script>"), [
    text("<script>alert(1)</script>"),
  ])
  assert.deepEqual(parseMarkup("<sup>未闭合"), [text("<sup>未闭合")])
})

test("粗体与换行", () => {
  assert.deepEqual(parseMarkup("**粗体 $x$**"), [
    { tag: "strong", text: "", children: [text("粗体 "), math("x")] },
  ])
  assert.deepEqual(parseMarkup("第一行<br/>第二行"), [
    text("第一行\n第二行"),
  ])
  assert.deepEqual(parseMarkup("**未闭合"), [text("**未闭合")])
})

test("论文问答的上下标与转义标签", () => {
  for (const a of ["S<sub>1</sub>", "S\\<sub>1\\</sub>", "S&lt;sub&gt;1&lt;/sub&gt;"]) {
    assert.equal(parseMarkup(a)[1].tag, "sub")
  }
  assert.equal(parseMarkup("x<sup>2</sup>")[1].tag, "sup")
  assert.deepEqual(parseMarkup("<img src=x>"), [text("<img src=x>")])
})
