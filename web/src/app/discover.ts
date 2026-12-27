export type Source = "openalex" | "arxiv"
export type Language = "all" | "en" | "zh"
export type Years = [number | null, number | null]
export interface Query {
  query: string
  sources: Source[]
  year_range: Years
  language: Language
  limit: number
}
export interface Hit {
  title: string
  authors: string[]
  source: Source
  source_id: string
  year?: number | null
  doi?: string | null
  abstract?: string | null
  landing_url?: string | null
  open_pdf_url?: string | null
  language?: string | null
  citation_count?: number | null
  possible_duplicate?: boolean
  links: string[]
  ticket: string
}
export interface Results {
  items: Hit[]
  statuses: { source: Source; status: string; count: number; message: string }[]
}
export type Assessment = { index: number; relevance: string; reason: string }
export type Payload = {
  kind: "expand" | "screen"
  query: string
  items: Hit[]
  profile_id: string
  revision: number
}
export type Estimate = {
  preview_id: string
  input_tokens: number
  output_tokens: number
  estimated_tokens: number
  requires_confirmation: boolean
}

export const names = { openalex: "OpenAlex", arxiv: "arXiv" }
export const languages = { all: "不限语言", en: "英文", zh: "中文" }
export const sampleQuery = "retrieval augmented generation"
const samples: [Source, string, string, number, number | null, string][] = [
  [
    "openalex",
    "Retrieval-Augmented Generation for Scientific Literature Reviews",
    "Lina Zhou, Noah Grant, Wei Yu",
    2025,
    126,
    "We investigate how passage retrieval affects the factual accuracy of literature reviews. A citation-aware pipeline links generated claims to source paragraphs and highlights conflicting evidence.",
  ],
  [
    "arxiv",
    "Measuring Evidence Quality in Retrieval-Augmented Generation",
    "Anna Lin, Alex Moore",
    2024,
    null,
    "Our study compares dense and hybrid retrieval on research questions with multiple sources. We isolate retrieval errors from generation errors by manually examining the evidence for each answer.",
  ],
  [
    "openalex",
    "When Should a Language Model Retrieve? Adaptive Search for Long-form Answers",
    "Jun Ye, Emma Park, Mila Reed",
    2025,
    0,
    "We present a retrieval strategy for long-form generation. The model requests additional evidence for uncertain claims and keeps a trace of passages used in the final draft.",
  ],
  [
    "arxiv",
    "Robust Passage Ranking for Grounded Generation",
    "Chloe Wang, Alan Davis",
    2023,
    null,
    "",
  ],
]
export function example(args: Query): Results {
  const items = samples
    .flatMap(([source, title, names, year, citation_count, abstract], i) => {
      if (
        !args.sources.includes(source) ||
        args.language === "zh" ||
        year < (args.year_range[0] || 1) ||
        year > (args.year_range[1] || 9999)
      )
        return []
      if (
        !args.query
          .toLowerCase()
          .split(/\s+/)
          .some((w) => [title, abstract].join(" ").toLowerCase().includes(w))
      )
        return []
      return [
        {
          source,
          title,
          year,
          citation_count,
          abstract,
          authors: names.split(", "),
          source_id: String(i),
          ticket: "demo" + i,
          links: [],
          language: "en",
        },
      ]
    })
    .slice(0, args.limit)
  return {
    items,
    statuses: args.sources.map((source) => ({
      source,
      status: "ok",
      count: items.filter((hit) => hit.source === source).length,
      message: "",
    })),
  }
}
