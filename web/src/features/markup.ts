// 将受支持的轻量行内标记解析为树；未知标签与未闭合标记保留为纯文本。
export type Part = {
  tag: "span" | "sup" | "sub" | "strong" | "b" | "i" | "em"
  text: string
  children?: Part[]
  math?: boolean
  display?: boolean
}

const OPEN = /^<(sup|sub|strong|b|i|em)>/i
const CLOSE = /^<\/(sup|sub|strong|b|i|em)\s*>/i

function escaped(source: string, at: number): boolean {
  let count = 0
  for (let i = at - 1; i >= 0 && source[i] === "\\"; i--) count++
  return count % 2 === 1
}

function findClosing(
  source: string,
  start: number,
  name: string,
  to: number,
): number {
  let depth = 1
  let at = start
  while (at < to) {
    const found = source.indexOf("<", at)
    if (found === -1 || found >= to) return -1
    const head = source.slice(found, Math.min(to, found + 16))
    const open = OPEN.exec(head)
    if (open && open[1].toLowerCase() === name) {
      depth++
      at = found + open[0].length
      continue
    }
    const close = CLOSE.exec(head)
    if (close && close[1].toLowerCase() === name) {
      depth--
      if (!depth) return found
      at = found + close[0].length
      continue
    }
    at = found + 1
  }
  return -1
}

function findBold(source: string, start: number, to: number): number {
  for (let at = start; at < to; at++) {
    if (source[at] === "\n") return -1
    if (source[at] !== "*") continue
    return source[at + 1] === "*" && at > start ? at : -1
  }
  return -1
}

function dollar(
  source: string,
  at: number,
  to: number,
): { part: Part; next: number } | undefined {
  if (escaped(source, at) || at + 1 >= to) return
  if (source[at + 1] === "$") {
    const close = source.indexOf("$$", at + 2)
    if (close === -1 || close + 2 > to) return
    const text = source.slice(at + 2, close)
    if (!text.trim()) return
    return {
      part: { tag: "span", text, math: true, display: true },
      next: close + 2,
    }
  }
  const first = source[at + 1]
  if (first === "$" || /\s/.test(first)) return
  for (let end = at + 1; end < to; end++) {
    if (source[end] === "\n") return
    if (source[end] !== "$" || escaped(source, end)) continue
    // 行内公式遵循 Pandoc 规则：开 $ 后不能是空白，闭 $ 前不能是空白且后面不能紧跟数字。
    if (/\s/.test(source[end - 1])) continue
    if (/\d/.test(source[end + 1] ?? "")) return
    return {
      part: {
        tag: "span",
        text: source.slice(at + 1, end),
        math: true,
        display: false,
      },
      next: end + 1,
    }
  }
  return
}

function parseRange(source: string, from: number, to: number): Part[] {
  const parts: Part[] = []
  let plain = ""
  const flush = () => {
    if (plain) {
      parts.push({ tag: "span", text: plain })
      plain = ""
    }
  }
  const add = (part: Part) => {
    flush()
    parts.push(part)
  }
  let at = from
  while (at < to) {
    const char = source[at]
    if (char === "<") {
      const head = source.slice(at, Math.min(to, at + 16))
      const open = OPEN.exec(head)
      if (open) {
        const name = open[1].toLowerCase()
        const inner = at + open[0].length
        const closeAt = findClosing(source, inner, name, to)
        if (closeAt !== -1) {
          const close = CLOSE.exec(
            source.slice(closeAt, Math.min(to, closeAt + 16)),
          )
          add({
            tag: name as Part["tag"],
            text: "",
            children: parseRange(source, inner, closeAt),
          })
          at = closeAt + close![0].length
          continue
        }
      }
    } else if (char === "*" && source[at + 1] === "*") {
      const closeAt = findBold(source, at + 2, to)
      if (closeAt !== -1) {
        add({
          tag: "strong",
          text: "",
          children: parseRange(source, at + 2, closeAt),
        })
        at = closeAt + 2
        continue
      }
    } else if (char === "$") {
      const math = dollar(source, at, to)
      if (math) {
        add(math.part)
        at = math.next
        continue
      }
    } else if (char === "\\") {
      const kind = source[at + 1]
      if (kind === "(" || kind === "[") {
        const close = source.indexOf(kind === "(" ? "\\)" : "\\]", at + 2)
        if (close !== -1 && close < to) {
          add({
            tag: "span",
            text: source.slice(at + 2, close),
            math: true,
            display: kind === "[",
          })
          at = close + 2
          continue
        }
      }
    }
    plain += char
    at++
  }
  flush()
  return parts
}

export function parseMarkup(input: string): Part[] {
  const source = input
    .replace(/\\?<(\/?(?:sub|sup))\\?>/gi, "<$1>")
    .replace(/&lt;(\/?(?:sub|sup))&gt;/gi, "<$1>")
    .replace(/<br\s*\/?>/gi, "\n")
  return parseRange(source, 0, source.length)
}
