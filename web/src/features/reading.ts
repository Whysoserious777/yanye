// 阅读助手共享类型与引用切分；与后端 evidence 字段保持一致。
export type Evidence = {
  id: string
  ref: number
  page_no: number | null
  paragraph_ordinal: number | null
  section: string | null
  quote: string
  bbox: number[] | null
  start_char?: number | null
  end_char?: number | null
}

export type CitePart = { text: string; ref?: number }

// 只把实际返回过的证据编号渲染为可点击引用，其余方括号内容原样保留。
export function citeSegments(text: string, refs: Iterable<number>): CitePart[] {
  const known = new Set(refs)
  const parts: CitePart[] = []
  const pattern = /\[(\d{1,5})\]/g
  let last = 0
  let match: RegExpExecArray | null
  while ((match = pattern.exec(text))) {
    const n = Number(match[1])
    if (!known.has(n)) continue
    if (match.index > last) parts.push({ text: text.slice(last, match.index) })
    parts.push({ text: match[0], ref: n })
    last = match.index + match[0].length
  }
  if (last < text.length) parts.push({ text: text.slice(last) })
  return parts.length ? parts : [{ text }]
}

export function evidenceFor(
  evidence: Evidence[],
  ref: number,
): Evidence | undefined {
  return (
    evidence.find((item) => item.ref === ref && item.page_no) ??
    evidence.find((item) => item.ref === ref)
  )
}

export function validBox(box: unknown): number[] | null {
  if (
    Array.isArray(box) &&
    box.length === 4 &&
    box.every((n) => typeof n === "number" && Number.isFinite(n) && n >= 0 && n <= 1000) &&
    box[0] < box[2] &&
    box[1] < box[3]
  )
    return box
  return null
}
