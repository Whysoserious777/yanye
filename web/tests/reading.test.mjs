import test from "node:test"
import assert from "node:assert/strict"
import { citeSegments, evidenceFor, validBox } from "../src/features/reading.ts"

test("只把已知证据编号渲染为可点击引用", () => {
  assert.deepEqual(citeSegments("见[2]与[9]和[2]。", [2]), [
    { text: "见" },
    { text: "[2]", ref: 2 },
    { text: "与[9]和" },
    { text: "[2]", ref: 2 },
    { text: "。" },
  ])
})

test("没有引用时原样返回文本", () => {
  assert.deepEqual(citeSegments("结论不引用原文。", [1]), [
    { text: "结论不引用原文。" },
  ])
  assert.deepEqual(citeSegments("[1]", []), [{ text: "[1]" }])
})

test("同一编号有多条证据时优先选择可定位到原页的项", () => {
  const evidence = [
    { id: "a", ref: 1, page_no: null, quote: "第一段" },
    { id: "b", ref: 1, page_no: 3, quote: "第二段" },
  ]
  assert.equal(evidenceFor(evidence, 1).id, "b")
  assert.equal(evidenceFor(evidence, 2), undefined)
})

test("只接受有效的解析坐标用于原文高亮", () => {
  assert.deepEqual(validBox([10, 20, 300, 400]), [10, 20, 300, 400])
  assert.deepEqual(validBox([0, 0, 1000, 1000]), [0, 0, 1000, 1000])
  assert.equal(validBox([300, 20, 10, 400]), null)
  assert.equal(validBox([0, 0, 1001, 10]), null)
  assert.equal(validBox(null), null)
  assert.equal(validBox("10,20,30,40"), null)
})
