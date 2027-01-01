<script setup lang="ts">
import { computed, ref, onBeforeUnmount, onMounted } from "vue"
import { useRoute } from "vue-router"
import { api, errorText, type Project, type Paper } from "../app/data"
import { readSettings, withModel, publicLink } from "../app/models"

type Evidence = {
  value: string
  page: number | null
  paragraph: number
  bbox: number[] | null
  quote: string
}
type Row = {
  id: string
  paper: string
  version: number
  title: string
  cells?: Record<string, Evidence[]>
  order: number
  error?: string
}
type Idea = {
  id: string
  hypothesis: string
  difference: string
  experiment: string
  metrics: string
  risk: string
  refs: number[]
  query: string
  conditions: string
  question: string
  job?: string
}
type Job = {
  id: string
  state: string
  kind: string
  created_at: string
  error_code?: string
  result: {
    question: string
    papers: Row[]
    dimensions: string[]
    summary?: { text: string; refs: number[] }[]
    summary_error?: boolean
    coverage?: number
    ideas: Idea[]
    source?: string
    proposal: string
    query: string
    critique?: string
    revision?: string
    choice?: string
    search?: {
      statuses: { source: string; status: string }[]
      items: {
        title: string
        year: number
        link?: string
        abstract: string
        source: string
      }[]
    }
  }
}
const props = defineProps<{
  project: Project
  papers: Paper[]
  user: string
}>()
const emit = defineEmits<{
  open: [
    {
      paper: Paper
      version: string
      initialPage: number
      initialBox: number[] | null
    },
  ]
}>()
const route = useRoute()
const versions = ref<string[]>([]),
  question = ref(props.project.goal || ""),
  dimensions = ref(
    "研究问题，方法，数据集，评价指标，主要结果，作者说明的局限",
  ),
  conditions = ref(""),
  focus = ref("")
const fields = computed(() =>
  Array.from(
    new Set(
      dimensions.value
        .split(/[,，、\n]/)
        .map((d) => d.trim())
        .filter(Boolean),
    ),
  ),
)
const jobs = ref<Job[]>([]),
  selected = ref(""),
  busy = ref(false),
  error = ref(""),
  creating = ref(false)
const edits = ref<Record<string, { proposal: string; query: string }>>({})
const comparisons = computed(() =>
  jobs.value.filter((j) => j.kind === "compare"),
)
const current = computed(() =>
  comparisons.value.find((j) => j.id === selected.value),
)
const data = computed(() => current.value?.result)
function showComparison(id: string) {
  selected.value = id
  creating.value = false
  error.value = ""
  document
    .querySelector(".research .workspace")
    ?.scrollIntoView({ block: "start" })
}
const covered = computed(
  () => data.value?.papers.filter((p) => p.cells).length || 0,
)
const references = computed(
  () =>
    data.value?.papers
      .slice()
      .sort((a, b) => (a.order ?? 999) - (b.order ?? 999))
      .flatMap((row) =>
        row.cells
          ? data.value!.dimensions.flatMap((d) =>
              row.cells![d].map((e) => ({ row, e })),
            )
          : [],
      ) || [],
)
const labels: Record<string, string> = {
  waiting: "等待选择下一步",
  running: "处理中",
  failed: "失败",
  partial_success: "部分成功",
  succeeded: "已完成",
  cancelled: "已取消",
}
const refinement = (id?: string) => jobs.value.find((j) => j.id === id)
let timer: number | undefined,
  disposed = false,
  seq = 0
onBeforeUnmount(() => {
  disposed = true
  window.clearTimeout(timer)
})
onMounted(() => load(String(route.query.job || "")))
async function load(id = "") {
  const request = ++seq
  window.clearTimeout(timer)
  try {
    const res = await api.get<Job[]>(
      "/projects/" + props.project.id + "/research",
    )
    if (disposed || request !== seq) return
    jobs.value = res.data
    const target = refinement(id)
    if (target || !selected.value)
      selected.value =
        target?.result.source || target?.id || comparisons.value[0]?.id || ""
    if (!selected.value) creating.value = true
    for (const j of comparisons.value)
      for (const i of j.result.ideas)
        edits.value[i.id] ??= {
          proposal: [
            i.hypothesis,
            "差异：" + i.difference,
            "对照实验：" + i.experiment,
            "指标：" + i.metrics,
            "风险：" + i.risk,
          ].join("\n"),
          query: i.query,
        }
  } catch (e) {
    error.value = errorText(e)
  } finally {
    if (
      !disposed &&
      request === seq &&
      jobs.value.some((j) => j.state === "running")
    )
      timer = window.setTimeout(() => load(), 2500)
  }
}
async function submit(kind: string, extra: Record<string, unknown> = {}) {
  if (busy.value) return
  busy.value = true
  error.value = ""
  try {
    const body = {
      kind,
      project_id: props.project.id,
      ...(kind === "compare"
        ? {
            question: question.value,
            versions: versions.value,
            dimensions: fields.value,
          }
        : { source: selected.value }),
      ...extra,
    }
    const { data: p } = await api.post("/research/preview", body)
    if (kind === "refine" || kind === "resume") {
      const { data: result } = await api.post("/research", {
        ...body,
        preview_id: p.preview_id,
      })
      await load(result.id)
      return
    }
    const settings = await readSettings(props.user)
    const profile = settings.items.find(
      (x) => x.id === p.profile_id && x.revision === p.revision,
    )
    if (!profile) throw new Error("模型配置有变化，请刷新")
    const retry = p.risk || ["summary", "papers"].includes(kind)
    const msg = [
      profile.model + " · 预计调用 " + p.calls + " 次",
      "输入约 " +
        p.input_tokens +
        "，输出上限 " +
        p.output_tokens +
        "，合计约 " +
        p.estimated_tokens +
        " Token。实际用量可能更低。",
    ]
    if (kind === "critique" || kind === "revision")
      msg.push(
        kind === "critique"
          ? "仅评估创新性、可行性和实验风险，不自动优化。"
          : "根据已有检索结果和评估意见优化一次，保留原案。",
      )
    if (p.pending.length)
      msg.push(
        "未解析论文按每篇最多 12 块估算。是否同意将以下完整 PDF 发送给 MinerU 解析？\n" +
          p.uploads.join("\n"),
      )
    if (retry) msg.push("重试可能重复计费，是否继续？")
    if (
      (p.requires_confirmation || p.pending.length || retry) &&
      !window.confirm(msg.join("\n"))
    )
      return
    const result = await withModel<{ id: string }>(
      props.user,
      profile,
      "/research",
      {
        ...body,
        preview_id: p.preview_id,
        confirmed: true,
        approve: !!p.pending.length,
        confirm_risk: retry,
      },
      200000,
    )
    creating.value = false
    await load(result.id)
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
function open(row: Row, e: Evidence) {
  const paper = props.papers.find((p) => p.id === row.paper)
  if (!paper || !e.page) {
    error.value = "原件或页码不可用，请核对摘录"
    return
  }
  emit("open", {
    paper,
    version: row.id,
    initialPage: e.page,
    initialBox: e.bbox,
  })
}
async function choose(job: Job, version: string) {
  try {
    await api.put("/ideas/" + job.id + "/choice", { version })
    await load()
  } catch (e) {
    error.value = errorText(e)
  }
}
</script>
<template>
  <main class="research">
    <div class="bar">
      <router-link :to="'/projects/' + project.id">← 课题论文</router-link
      ><button @click="load()">刷新</button>
    </div>
    <div class="workspace">
      <div class="history" role="navigation" aria-label="历史对比">
        <button class="primary" :disabled="busy" @click="creating = true">
          ＋ 新建对比
        </button>
        <h2>历史对比 · {{ comparisons.length }}</h2>
        <p v-if="!comparisons.length">对比记录会保存在这里。</p>
        <div class="records">
          <button
            v-for="j in comparisons"
            :key="j.id"
            :disabled="busy"
            :aria-current="!creating && selected === j.id ? 'true' : undefined"
            :title="j.result.question"
            @click="showComparison(j.id)"
          >
            <span>{{ j.result.question }}</span>
            <small
              >{{
                new Date(j.created_at).toLocaleString("zh-CN", {
                  month: "numeric",
                  day: "numeric",
                  hour: "2-digit",
                  minute: "2-digit",
                })
              }}
              · {{ j.result.papers.length }} 篇 · {{ labels[j.state] }}</small
            >
          </button>
        </div>
      </div>
      <div class="content">
        <h1>文献对比与创新</h1>
        <p v-if="error" role="alert">{{ error }}</p>
        <section v-if="creating">
          <h2>研究问题</h2>
          <textarea
            v-model="question"
            maxlength="500"
            placeholder="这些方法在不同数据规模下的表现有何差异？"
          />
          <h2>对比维度 · {{ fields.length }} / 12</h2>
          <input v-model="dimensions" placeholder="用逗号分隔，可增减字段" />
          <h2>课题全文 · 已选 {{ versions.length }} 篇</h2>
          <p v-if="!papers.length">请先在课题中关联论文并补充全文。</p>
          <div class="pick">
            <label v-for="p in papers" :key="p.id"
              ><input
                type="checkbox"
                v-model="versions"
                :disabled="!p.current_version_id"
                :value="p.current_version_id"
              />{{ p.title }}
              <small>{{
                !p.current_version_id
                  ? "待补全文"
                  : p.parse_state === "ready"
                    ? "已解析"
                    : "按需解析"
              }}</small></label
            >
          </div>
          <p v-if="versions.length > 20" role="alert">
            已选 {{ versions.length }} 篇，请至少取消选择
            {{ versions.length - 20 }} 篇
          </p>
          <p v-else-if="versions.length < 2">
            请选择 2～20 篇全文。单篇可在阅读器中总结。
          </p>
          <div class="bar">
            <button v-if="current" @click="creating = false">收起</button
            ><button
              class="primary"
              :disabled="
                busy ||
                !question.trim() ||
                !fields.length ||
                fields.length > 12 ||
                versions.length < 2 ||
                versions.length > 20
              "
              @click="submit('compare')"
            >
              开始对比
            </button>
          </div>
        </section>
        <template v-else-if="current && data">
          <section>
            <h2>{{ data.question }}</h2>
            <p>
              {{ labels[current.state] }} · 已抽取 {{ covered }} /
              {{ data.papers.length }} 篇 {{ current.error_code }}
            </p>
            <div class="scroll">
              <table>
                <thead>
                  <tr>
                    <th>论文</th>
                    <th v-for="d in data.dimensions" :key="d">{{ d }}</th>
                  </tr>
                </thead>
                <tbody>
                  <tr v-for="row in data.papers" :key="row.id">
                    <th>{{ row.title }} · V{{ row.version }}</th>
                    <template v-if="row.cells"
                      ><td v-for="d in data.dimensions" :key="d">
                        <span v-if="!row.cells[d].length">原文未找到说明</span>
                        <details v-for="e in row.cells[d]" :key="e.paragraph">
                          <summary>
                            {{ e.value }}
                            <b
                              >[{{
                                references.findIndex((r) => r.e === e) + 1
                              }}]</b
                            >
                          </summary>
                          <p>{{ e.quote }}</p>
                          <button :disabled="!e.page" @click="open(row, e)">
                            {{
                              e.page
                                ? "原文第 " +
                                  e.page +
                                  " 页 · 段落 " +
                                  e.paragraph
                                : "无法定位原页"
                            }}
                          </button>
                        </details>
                      </td></template
                    >
                    <td v-else :colspan="data.dimensions.length">
                      {{ row.error || "等待抽取" }}
                      <button
                        v-if="
                          ['failed', 'partial_success'].includes(current.state)
                        "
                        :disabled="busy"
                        @click="submit('papers', { versions: [row.id] })"
                      >
                        仅重试此篇
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
            <p v-if="covered < 2">至少两篇抽取成功后才能生成综合结论。</p>
            <h2 v-if="data.summary">综合结论 · 覆盖 {{ data.coverage }} 篇</h2>
            <p v-for="s in data.summary" :key="s.text">
              {{ s.text }}
              <button
                v-for="n in s.refs"
                :key="n"
                @click="open(references[n - 1].row, references[n - 1].e)"
              >
                [{{ n }}]
              </button>
            </p>
            <button
              v-if="data.summary_error && current.state === 'failed'"
              :disabled="busy"
              @click="submit('summary')"
            >
              仅重试汇总
            </button>
          </section>
          <section v-if="data.summary">
            <h2>创新探索</h2>
            <input
              v-model="focus"
              :placeholder="'研究问题（默认沿用） ' + data.question"
              maxlength="500"
            />
            <textarea
              v-model="conditions"
              placeholder="可选，补充时间、算力、数据条件"
              maxlength="1000"
            />
            <button
              class="primary"
              :disabled="
                busy ||
                !['partial_success', 'succeeded'].includes(current.state)
              "
              @click="
                submit('ideas', {
                  question: focus || data.question,
                  conditions,
                })
              "
            >
              {{ busy ? "处理中…" : "生成待验证假设" }}
            </button>
            <p>
              查找相似研究不消耗模型 Token。查看结果后，可按需进行 AI
              创新性评估和方案优化。
            </p>
          </section>
          <section v-for="(idea, i) in data.ideas" :key="idea.id">
            <h2>方向 {{ i + 1 }} · {{ idea.hypothesis }}</h2>
            <p>{{ idea.question }} {{ idea.conditions }}</p>
            <p>
              文献依据
              <button
                v-for="n in idea.refs"
                :key="n"
                @click="open(references[n - 1].row, references[n - 1].e)"
              >
                [{{ n }}]
              </button>
            </p>
            <template v-if="!idea.job">
              <textarea
                rows="6"
                v-model="edits[idea.id].proposal"
                maxlength="3000"
              />
              <input
                v-model="edits[idea.id].query"
                aria-label="检索词"
                maxlength="240"
              />
              <div class="bar">
                <small>尚未检索 · 仅发送检索词，不调用模型</small
                ><button
                  class="primary"
                  :disabled="busy"
                  @click="
                    submit('refine', { idea_id: idea.id, ...edits[idea.id] })
                  "
                >
                  查找相似研究
                </button>
              </div>
            </template>
            <template
              v-for="j in jobs.filter((x) => x.id === idea.job)"
              :key="j.id"
            >
              <p>
                {{ labels[j.state] }} · {{ j.result.query }} · OpenAlex / arXiv
                · 最多 10 篇
              </p>
              <div class="columns">
                <article>
                  <h3>原案</h3>
                  {{ j.result.proposal }}
                </article>
                <article v-if="j.result.critique">
                  <h3>AI 创新性评估</h3>
                  {{ j.result.critique || "等待评估" }}
                </article>
                <article v-if="j.result.revision">
                  <h3>优化方案</h3>
                  {{ j.result.revision || "等待修订" }}
                </article>
              </div>
              <template v-if="j.result.search">
                <p v-for="s in j.result.search.statuses" :key="s.source">
                  {{ s.source }} ·
                  {{ s.status === "ok" ? "检索成功" : "来源不可用" }}
                </p>
                <p
                  v-if="
                    j.result.search.statuses.every((s) => s.status !== 'ok')
                  "
                >
                  检索失败，已暂停评估。
                </p>
                <p v-else-if="!j.result.search.items.length">
                  本次检索范围内未找到匹配，缺少相似文献证据。
                </p>
                <div
                  v-for="(h, k) in j.result.search.items"
                  :key="k"
                  class="hit"
                >
                  [{{ k + 1 }}] {{ h.source }} · {{ h.year || "年份未知" }} ·
                  {{ h.abstract ? "摘要" : "题录" }} ·
                  <a
                    v-if="publicLink(h.link)"
                    :href="publicLink(h.link)"
                    target="_blank"
                    rel="noopener noreferrer"
                    >{{ h.title }} ↗</a
                  ><span v-else>{{ h.title }}</span>
                  <details v-if="h.abstract">
                    <summary>查看摘要</summary>
                    <p>{{ h.abstract }}</p>
                  </details>
                </div>
              </template>
              <div
                v-if="['waiting', 'failed', 'cancelled'].includes(j.state)"
                class="bar"
              >
                <small>{{
                  j.error_code || "下一步可选，调用模型前会按当前材料估算用量。"
                }}</small>
                <button
                  v-if="
                    !j.result.search?.statuses.some((s) => s.status === 'ok')
                  "
                  :disabled="busy"
                  @click="submit('resume', { source: j.id })"
                >
                  重新检索 · 不消耗模型 Token
                </button>
                <button
                  v-else-if="!j.result.critique"
                  class="primary"
                  :disabled="busy"
                  @click="submit('critique', { source: j.id })"
                >
                  AI 创新性评估
                </button>
                <button
                  v-else
                  class="primary"
                  :disabled="busy"
                  @click="submit('revision', { source: j.id })"
                >
                  优化研究方案
                </button>
              </div>
              <div v-if="j.state === 'succeeded'" class="bar">
                <button
                  v-for="v in ['original', 'revision']"
                  :key="v"
                  @click="choose(j, v)"
                >
                  {{ j.result.choice === v ? "已采用" : "采用"
                  }}{{ v === "original" ? "原案" : "优化方案" }}
                </button>
              </div>
            </template>
          </section>
        </template>
      </div>
    </div>
  </main>
</template>
<style scoped>
.research {
  max-width: 1520px;
  margin: auto;
  width: 100%;
  overflow-wrap: anywhere;
}
.workspace {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  gap: 28px;
  scroll-margin-top: 18px;
}
.history {
  align-self: start;
  position: sticky;
  top: 16px;
  min-width: 0;
}
.history .primary {
  width: 100%;
}
.history h2 {
  font-size: 14px;
  color: #59716c;
  margin: 22px 8px 10px;
}
.records {
  overflow: auto;
  max-height: calc(100dvh - 180px);
}
.records button {
  display: block;
  width: 100%;
  text-align: left;
  padding: 12px;
  border-radius: 9px;
  color: #304642;
  line-height: 1.5;
  margin-bottom: 4px;
}
.records span {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.records small {
  display: block;
  font-size: 12px;
  font-weight: 400;
  margin: 5px 0 0;
}
.records button:hover {
  background: #f0f6f4;
}
.records [aria-current="true"] {
  background: #dff1ec;
  color: #095b50;
  box-shadow: inset 3px 0 #16766b;
}
@media (max-width: 850px) {
  .workspace {
    grid-template-columns: minmax(0, 1fr);
    gap: 14px;
  }
  .history {
    position: static;
  }
  .records {
    max-height: 155px;
  }
  .history h2 {
    margin: 10px 0 4px;
  }
}
.bar,
.pick label {
  flex-wrap: wrap;
  display: flex;
  align-items: center;
  gap: 12px;
  justify-content: space-between;
  margin: 12px 0;
}
section {
  border: 1px solid #dae3e1;
  background: white;
  padding: 20px;
  border-radius: 14px;
  margin: 18px 0;
}
h1 {
  font-size: 24px;
  font-weight: 650;
}
h2,
h3 {
  font-size: 17px;
  font-weight: 600;
  margin: 14px 0 8px;
}
p,
small {
  color: #637471;
  margin: 8px 0;
  line-height: 1.7;
}
button,
a,
b {
  color: #126e64;
  font-weight: 550;
}
button {
  padding: 5px 9px;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
.primary {
  background: #16766b;
  color: white;
  border-radius: 8px;
  padding: 9px 16px;
}
input:not([type="checkbox"]),
textarea,
select {
  width: 100%;
  border: 1px solid #cedad7;
  border-radius: 8px;
  padding: 10px;
  margin: 6px 0;
  background: white;
}
.pick {
  max-height: 270px;
  overflow: auto;
}
.pick label {
  justify-content: flex-start;
  cursor: pointer;
}
.pick small {
  margin-left: auto;
  white-space: nowrap;
}
.scroll {
  overflow: auto;
  margin: 18px 0;
}
th,
td {
  min-width: 190px;
  padding: 12px;
  border: 1px solid #dee7e5;
  text-align: left;
  vertical-align: top;
  font-size: 14px;
  line-height: 1.65;
}
th {
  background: #f3f8f7;
}
summary {
  cursor: pointer;
}
.hit {
  border-top: 1px solid #dee7e5;
  padding: 12px 0;
  line-height: 1.7;
}
.hit summary {
  color: #637471;
  font-size: 14px;
}
.columns {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(240px, 100%), 1fr));
  gap: 14px;
}
article {
  white-space: pre-line;
  background: #f5f8f8;
  line-height: 1.8;
  padding: 14px;
  border-radius: 10px;
}
[role="alert"] {
  color: #a64421;
  position: sticky;
  top: 0;
  background: #fff5e8;
  padding: 10px;
  z-index: 2;
}
</style>
