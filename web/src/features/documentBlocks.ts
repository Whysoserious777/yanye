export type NodeKind =
  "paragraph" | "h2" | "h3" | "figure" | "table" | "formula"
export type Part = {
  kind: NodeKind
  text: string
  material?: string
  rows?: string[][]
}
export type Chapter = {
  title: string
  text: string
  nodes?: Part[]
  sources?: string[]
}
export type Source = {
  title: string
  author: string
  year?: number
  journal?: string
}
export type FrontMatter = { zh: string; en: string; zh_keywords: string; en_keywords: string }
export type Catalog = {
  detached?: string[]
  front_matter?: Partial<FrontMatter>
  version: number
  papers: string[]
  references: Record<string, Source>
  figures: { id: string; name: string }[]
  style: string
}
export const parts = (b: Chapter): Part[] =>
  b.nodes ?? [{ kind: "paragraph", text: b.text }]
export function order(blocks: Chapter[], papers: string[]) {
  const ids = new Set<string>()
  for (const b of blocks)
    for (const n of parts(b))
      if (n.kind === "paragraph")
        for (const m of n.text.matchAll(/\[([0-9]{1,8})\]/g)) {
          const id = (b.sources ?? papers)[Number(m[1]) - 1]
          if (id) ids.add(id)
        }
  return [...ids]
}
export function numbered(text: string, from: string[], to: string[]) {
  return text.replace(/\[([0-9]{1,8})\]/g, (raw, i) => {
    const at = to.indexOf(from[Number(i) - 1])
    return at < 0 ? raw : "[" + (at + 1) + "]"
  })
}
export function reference(s: Source | undefined, style: string) {
  if (!s) return "引用来源缺失"
  const author = s.author || "【待补作者】",
    year = s.year || "【待补年份】"
  return style === "ieee"
    ? author +
        ", “" +
        s.title +
        ",” " +
        (s.journal ? s.journal + ", " : "") +
        year +
        "."
    : author +
        ". " +
        s.title +
        (s.journal ? "[J]. " + s.journal + ", " : "[Z]. ") +
        year +
        "."
}
