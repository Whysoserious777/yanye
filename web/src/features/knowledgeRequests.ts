export type KnowledgeRequest = {
  kind: string
  query: string
  matched: number
  unavailable: boolean
  refs: number[]
}

const labels: Record<string, string> = {
  definition: "概念定义",
  metric: "指标与条件",
  method: "研究方法",
  counter: "反例与局限",
  general: "原文核查",
}

export function describeRequest(request: KnowledgeRequest) {
  const query = request.query.replace(/^expand_topic:(T\d+) /, "主题 $1 · ")
  const result = request.unavailable
    ? "所选论文或主题不存在，已跳过"
    : !request.matched
      ? "未命中原文"
      : request.refs.length
        ? "新增参考片段 " + request.refs.join("、")
        : "命中原文，未新增参考片段"
  return [labels[request.kind] || labels.general, query, result].join(" · ")
}
