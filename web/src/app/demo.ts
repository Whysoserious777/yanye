import { useLibrary, type Paper } from "./data"

const samples: [string, string, number, string[], number][] = [
  [
    "Retrieval-Augmented Generation for Open-Domain Research",
    "Mia Chen, Oliver Lin, Ian Wu",
    2025,
    ["1"],
    3.82,
  ],
  [
    "多模态大模型中的视觉语义对齐研究",
    "顾一舟，许晓白，林安",
    2025,
    ["2"],
    6.18,
  ],
  [
    "Agent Memory: Principles and Evaluation",
    "Yuan Wu, Stella Grant",
    2024,
    ["3"],
    0,
  ],
  [
    "Learning to Rank with Contextual Embeddings",
    "Finn Harris, Hao Li",
    2024,
    ["1", "4"],
    8.16,
  ],
  [
    "基于知识图谱增强的学术文献推荐方法",
    "周思遥，钟闻，池清",
    2025,
    ["4"],
    2.65,
  ],
  [
    "Grounding Language Models in Scientific Evidence",
    "Alice Gao, Miles Diaz",
    2024,
    ["1"],
    4.02,
  ],
  ["图文跨模态检索的对比学习策略", "季川，陈青", 2023, ["2"], 0],
  [
    "Robust Evaluation of Language Agents",
    "Lily Zhu, Nolan Park",
    2024,
    ["3"],
    5.83,
  ],
  ["长上下文推理中的信息压缩与记忆机制", "苏南，陈云", 2025, ["3"], 7.63],
  [
    "Large-Scale Semantic Search in Digital Libraries",
    "Milo Lin, Owen Xu",
    2023,
    ["4"],
    3.33,
  ],
  [
    "Efficient Multimodal Instruction Tuning",
    "Amelia Shi, Jack Pan",
    2024,
    ["2"],
    1.28,
  ],
  ["生成式检索的可信性与事实一致性评估", "宁清，方远", 2024, ["1"], 0],
]
export function initDemo(db: ReturnType<typeof useLibrary>) {
  db.demo = true
  db.projects = [
    "检索增强生成",
    "多模态学习",
    "智能体与记忆",
    "学术信息检索",
  ].map((title, i) => ({ title, id: String(i + 1) }))
  db.papers = samples.map(
    ([title, authors, year, project_ids, size], i): Paper => {
      const id = "sample" + i,
        created_at = new Date(Date.now() - 86400000 * i).toISOString()
      const size_bytes = Math.round(size * 1000000)
      const current_version_id = size ? id + "-v1" : undefined
      if (current_version_id)
        db.versions.push({
          paper_id: id,
          id: current_version_id,
          version_no: 1,
          size_bytes,
          created_at,
          filename: title + ".pdf",
        })
      return {
        id,
        title,
        authors,
        year,
        project_ids,
        size_bytes,
        version_count: size ? 1 : 0,
        current_version_id,
        created_at,
        updated_at: created_at,
      }
    },
  )
  db.user = {
    id: "demo",
    username: "林知远",
    limit_bytes: 500000000,
    max_file_bytes: 30000000,
    used_bytes: db.papers.reduce((n, x) => n + x.size_bytes, 0),
  }
  db.recent = ["sample0", "sample1", "sample3", "sample5"]
}
