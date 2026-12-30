import test from "node:test"
import assert from "node:assert/strict"
import { groupPages } from "../src/features/pages.ts"

function row(number, page, visuals = []) {
  return {
    number,
    page,
    visuals,
    label: "段落 " + number,
    section: "论文",
    heading: false,
    text: "正文 " + number,
  }
}

test("跨页参考文献截图保留锚点段落与全部截图", () => {
  const shots = [8, 9, 10].map((page, index) => ({
    index,
    kind: "references",
    box: null,
    page,
    after: true,
    legacy: true,
  }))
  const rows = [row(50, 8, shots), row(51, 8), row(52, 9), row(53, 10)]
  const full = groupPages(rows, true)
  assert.deepEqual(
    full.map((group) => group.page),
    [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
  )
  assert.deepEqual(
    full[7].items.map((item) => item.number),
    [50, 51],
  )
  assert.deepEqual(
    full[7].items[0].visuals.map((visual) => visual.page),
    [8],
  )
  assert.deepEqual(
    full[8].items.map((item) => item.number),
    [-2, 52],
  )
  assert.deepEqual(
    full[8].items[0].visuals.map((visual) => visual.page),
    [9],
  )
  assert.deepEqual(
    full[9].items.map((item) => item.number),
    [-3, 53],
  )
  // 自定义范围模式：每页只出现一组，页码升序。
  const custom = groupPages(rows, false)
  assert.deepEqual(
    custom.map((group) => group.page),
    [8, 9, 10],
  )
  assert.deepEqual(
    custom.map((group) => group.items.length),
    [2, 2, 2],
  )
})

test("空页码沿用上一段页码，全文页数取最大页码", () => {
  const rows = [
    row(1, null),
    row(2, 5),
    row(3, null),
    row(4, 5, [
      {
        index: 0,
        kind: "references",
        box: null,
        page: 12,
        after: true,
        legacy: true,
      },
    ]),
  ]
  const full = groupPages(rows, true)
  assert.equal(full.length, 12)
  assert.deepEqual(
    full[4].items.map((item) => item.number),
    [1, 2, 3, 4],
  )
  assert.deepEqual(
    full[11].items.map((item) => item.number),
    [-1],
  )
  // 超过 2000 页时只返回有内容的页，仍按页码升序。
  const sparse = groupPages(rows, true, 3000)
  assert.deepEqual(
    sparse.map((group) => group.page),
    [5, 12],
  )
})
