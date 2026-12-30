import type { Metadata } from "./data"

function clean(raw: unknown, max: number) {
  const value = Array.isArray(raw)
    ? raw.join(", ")
    : typeof raw === "string"
      ? raw
      : ""
  const text = value.replace(/\s+/g, " ").trim()
  return text.length <= max &&
    !/^(?:untitled|anonymous|unknown|user|admin(?:istrator)?|Microsoft Word\b.*|[^\n]*\.(?:docx?|pdf))$/i.test(
      text,
    )
    ? text
    : ""
}

// 只读取明确的出版日期，不使用文件时间、收稿日期或参考文献的年份。
function publicationYear(text: string) {
  const patterns = [
    /(?:date of publication|published(?: online)?|publication date|published on|出版日期|出版时间|发表日期|发表于)[^\d\n]{0,18}(?:\d{1,2}[ ,./-]+[a-z]*[ ,./-]*)?((?:18|19|20)\d{2})\b/gi,
    /(?:vol(?:ume)?\.?\s*\d+|第\s*\d+\s*卷)[^\n]{0,65}?\b((?:18|19|20)\d{2})\b/gi,
    /(?:^|\n)\s*((?:18|19|20)\d{2})\s*年\s*\d+\s*月[^\n]{0,40}第\s*\d+\s*卷/g,
  ]
  for (const pattern of patterns) {
    const years = new Set(
      Array.from(text.matchAll(pattern), (m) => Number(m[1])).filter(
        (y) => y <= new Date().getFullYear() + 1,
      ),
    )
    if (years.size) return years.size === 1 ? [...years][0] : undefined
  }
}

export async function inspectPdf(
  file: Blob,
  signal: AbortSignal,
): Promise<Partial<Metadata>> {
  const [pdfjs, worker, data] = await Promise.all([
    import("pdfjs-dist"),
    import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
    file.arrayBuffer(),
  ])
  if (signal.aborted) return {}
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default
  const task = pdfjs.getDocument({
    data,
    cMapUrl: "/pdf-assets/cmaps/",
    cMapPacked: true,
    standardFontDataUrl: "/pdf-assets/standard_fonts/",
  })
  const stop = () => {
    void task.destroy().catch(() => {})
  }
  signal.addEventListener("abort", stop, { once: true })
  try {
    const pdf = await task.promise
    const meta = await pdf.getMetadata().catch(() => null)
    const info = (meta?.info || {}) as Record<string, unknown>
    const xmp = (key: string) => meta?.metadata?.get(key)
    const out: Partial<Metadata> = {}
    const items = await pdf
      .getPage(1)
      .then((p) => p.getTextContent())
      .then((c) => c.items)
      .catch(() => [])
    const lines: { text: string; height: number }[] = []
    let next = true
    for (const item of items) {
      if (!("str" in item)) continue
      if (next) lines.push({ text: "", height: 0 })
      const line = lines[lines.length - 1]
      if (item.str.trim()) line.height = Math.max(line.height, item.height)
      line.text += item.str
      next = item.hasEOL
    }
    const rows = lines
      .map((l) => ({ ...l, text: l.text.trim() }))
      .filter((l) => l.text)
    const page = rows
      .map((l) => l.text)
      .join("\n")
      .slice(0, 18000)
      .split(/\n\s*(?:references|参考文献)\s*\n/i)[0]
    const header = page.split(/\n\s*(?:abstract\b|摘\s*要)/i)[0].slice(0, 2200)
    const title = clean(info.Title, 500) || clean(xmp("dc:title"), 500)
    if (title) out.title = title
    else {
      const top = rows.slice(0, 10)
      const peak = Math.max(...top.map((l) => l.height))
      const start = top.findIndex((l) => l.height === peak)
      const block = []
      for (const l of top.slice(start)) {
        if (l.height < peak * 0.92 || block.length === 4) break
        block.push(l.text)
      }
      const candidate = clean(block.join(" "), 500)
      if (
        peak >= 14 &&
        rows.some((l) => l.height < peak * 0.78) &&
        candidate.length >= 6 &&
        !/^(?:abstract|摘要|doi|vol\.|arxiv|IEEE TRANSACTIONS)/i.test(candidate)
      )
        out.title = candidate
    }
    const authors =
      clean(xmp("dc:creator"), 5000) ||
      clean(info.Author, 5000) ||
      clean(
        header.match(/(?:^|\n)(?:authors?|作者)\s*[:：]\s*([^\n]+)/i)?.[1],
        500,
      )
    if (authors) out.authors = authors
    const venue =
      clean(xmp("prism:publicationname"), 500) ||
      clean(
        header.match(
          /(?:^|\n)(?:journal|conference|published in|期刊|会议名称)\s*[:：]\s*([^\n]+)/i,
        )?.[1],
        500,
      ) ||
      clean(header.match(/(?:^|\n)([^\n]{5,150}?),\s*vol\.\s*\d+/i)?.[1], 150)
    if (venue) out.venue = venue
    const year = publicationYear(
      "publication date " +
        clean(xmp("prism:publicationdate"), 50) +
        "\n" +
        header,
    )
    if (year) out.year = year
    const doiText = [
      xmp("prism:doi"),
      xmp("dc:identifier"),
      info.Subject,
      page
        .match(
          /(?:digital object identifier|doi\s*[:：]|doi\.org\/)\s*10\.[^\s]+/gi,
        )
        ?.join(" "),
    ].join("\n")
    const dois = new Set(
      Array.from(doiText.matchAll(/10\.\d{4,9}\/[-._;()/:a-z0-9]+/gi), (m) =>
        m[0].toLowerCase().replace(/[.;,]+$/, ""),
      ),
    )
    if (dois.size === 1 && [...dois][0].length <= 300) out.doi = [...dois][0]
    const summary = page.match(
      /(?:^|\n)\s*(?:abstract\b|摘\s*要)\s*[:：—–-]?\s*([\s\S]{20,6000}?)\n\s*(?:index terms|key\s*words|关键词|关 键 词|(?:i\.|1\.?)\s+introduction|一、引言)/i,
    )?.[1]
    if (summary) out.abstract = clean(summary, 6000)
    return out
  } finally {
    signal.removeEventListener("abort", stop)
    if (!signal.aborted) stop()
  }
}
