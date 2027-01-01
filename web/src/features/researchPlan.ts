export const planLabels = {
  empirical: {
    background: "研究背景",
    baseline: "最接近的已有方法",
    gap: "研究空白",
    contribution: "拟议创新点",
    approach: "技术路线",
    feasibility: "可行性与资源",
    validation: "对照实验与否证条件",
  },
  review: {
    background: "综述背景",
    baseline: "主要研究路线",
    gap: "争议与研究空白",
    contribution: "核心比较视角",
    approach: "分类与比较框架",
    feasibility: "文献范围与可行性",
    validation: "证据核对方法",
  },
}
export type Mode = keyof typeof planLabels
export type Plan = Partial<Record<keyof typeof planLabels.empirical, string>>
export type Proposal = { plan: Plan; direction?: string }
export const modeName = { empirical: "研究型论文", review: "综述型论文" }
