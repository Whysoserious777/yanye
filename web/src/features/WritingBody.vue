<script setup lang="ts">
import FrontMatterEditor from "./FrontMatterEditor.vue"
import ChapterEditor from "./ChapterEditor.vue"
import ManuscriptVersions from "./ManuscriptVersions.vue"
import ChapterView from "./ChapterView.vue"
import { order, reference, type Catalog, type Chapter } from "./documentBlocks"
import { describeRequest, type KnowledgeRequest } from "./knowledgeRequests"
import { ref, computed, onMounted, onBeforeUnmount, watch } from "vue"
import { ElMessage, ElMessageBox } from "element-plus"
import { api, errorText } from "../app/data"
import { withModel, readSettings } from "../app/models"

const props = defineProps<{
  id: string
  user: string
  version: number
  language: string
  chapters: { title: string }[]
  ready: boolean
  dirty: boolean
}>()
const emit = defineEmits<{
  body: [exists: boolean]
  lock: [value: boolean]
  refresh: [id: string]
  editing: [value: boolean]
}>()
type Profile = { profile_id: string; revision: number }
type Job = Profile & {
  id: string
  state: string
  scenario: string
  attempt: number
  completed: number
  total: number
  error_code: string
  targets?: (number | null)[]
  counts?: number[]
  risk: boolean
  plan?: {
    source: string
    thesis: string
    terms: string[]
    goals: { objective: string }[]
  }
  units_completed?: number
  units_total?: number
  pause_requested: boolean
}
const pairKinds: Record<string, string> = {
  conditions: "实验条件或指标口径不同",
  time: "版本或研究时期变化",
  disagreement: "结论可能相反",
  uncertain: "比较条件待补充",
}
type Block = Chapter & {
  title: string
  text: string
  edited: boolean
  summary?: string
  retrieval?: {
    category?: string
    queries: string[]
    requests?: KnowledgeRequest[]
    added: number
    stop: string
    pool_size?: number
    audit?: {
      review?: {
        status: "passed" | "pending" | "revised"
        reason?: string
        original?: string
        candidate?: string
        issues: {
          paragraph: number
          kind: string
          reason: string
          fix: string
        }[]
        followup?: { paragraph: number; reason: string; fix: string }[]
        remaining?: { paragraph: number; reason: string }[]
      }
      materials?: {
        source: string
        name: string
        revision: number
        role: "idea" | "note" | "experiment"
        location: string
        text?: string
        metric?: string
        unit?: string
        cells?: { cell: string; value: string | null; omitted?: boolean }[]
      }[]
      pair?: { kind: string; papers: number[]; refs: number[] }
      topic: string
      papers: number[]
      cited: number[]
      refs: number[]
    }[]
  }
  evidence: {
    paper: number
    title?: string
    year?: number | null
    pages?: number[]
    excerpt?: boolean
    section?: string
    authors?: string
    doi?: string
    page: number | null
    paragraph: number
    text: string
  }[]
}
const strategies: Record<string, string> = {
  intro: "绪论与背景 · 概念、动机和问题范围",
  review: "文献综述 · 多篇来源与研究路线对比",
  method: "研究方法 · 假设、步骤和适用边界",
  experiment: "实验与结果 · 基线、指标和实验条件",
  discussion: "讨论与结论 · 局限和反例",
  general: "一般章节 · 按写作要点选择依据",
}
const reasons: Record<string, string> = {
  limit: "已完成一轮补查，仍需核对依据",
  no_new: "补查未找到新片段",
  duplicate: "补查词重复，已停止",
  empty: "未找到原文片段",
  invalid: "未能解析补查建议，沿用首轮结果",
  sufficient: "模型未建议补查",
  no_papers: "未选论文，跳过原文检索",
}
const path = "/manuscripts/" + props.id + "/writing"
const base = "/manuscripts/" + props.id
const catalog = ref<Catalog>()
const numbers = computed(() => order(blocks.value, catalog.value?.papers ?? []))
function finishEdit() {
  editing.value = false
  void sync()
}
const reviewUnits = ref(true)
const mode = ref("auto"),
  job = ref<Job>(),
  blocks = ref<Block[]>([]),
  selected = ref(0),
  editing = ref(false),
  text = ref(""),
  busy = ref(false),
  error = ref(""),
  loaded = ref(false)
const total = ref<number | string>(""),
  pages = ref<number | string>(""),
  density = ref<number | string>(300)
const perChapter = ref<(number | string)[]>([])
const pageMode = ref(false)
const optionsKey = "writing-options:" + props.user + ":" + props.id
function rememberOptions() {
  try {
    sessionStorage.setItem(
      optionsKey,
      JSON.stringify({
        language: props.language,
        chapters: props.chapters,
        total: total.value,
        pages: pages.value,
        density: density.value,
        pageMode: pageMode.value,
        perChapter: perChapter.value,
        mode: mode.value,
        review: reviewUnits.value,
      }),
    )
  } catch {
    ElMessage.warning("浏览器未能保留篇幅设置")
  }
}
onMounted(() => {
  window.addEventListener("pagehide", rememberOptions)
  try {
    const cached = JSON.parse(sessionStorage.getItem(optionsKey) || "null")
    if (cached?.language !== props.language) return
    total.value = cached.total
    pages.value = cached.pages
    density.value = cached.density
    pageMode.value = cached.pageMode
    mode.value = cached.mode
    reviewUnits.value = cached.review
    if (JSON.stringify(cached.chapters) === JSON.stringify(props.chapters))
      perChapter.value = cached.perChapter
  } catch {
    /* 无法读取时沿用默认值 */
  }
})
onBeforeUnmount(() => {
  window.removeEventListener("pagehide", rememberOptions)
  rememberOptions()
})
const english = computed(() => props.language === "en")
const measure = computed(() => (english.value ? "词" : "字"))
const goal = computed(() =>
  english.value && pageMode.value
    ? Number(pages.value) * Number(density.value)
    : Number(total.value),
)
watch(
  () => JSON.stringify(props.chapters),
  () => {
    perChapter.value = []
  },
)
const settings = computed(() =>
  props.chapters.map((_, i) =>
    perChapter.value[i] == null || perChapter.value[i] === ""
      ? null
      : Number(perChapter.value[i]),
  ),
)
const distributed = computed(() => {
  const amounts = settings.value.slice()
  const missing = amounts.filter((v) => v === null).length
  if (!missing || !goal.value) return amounts
  const left = goal.value - amounts.reduce<number>((s, v) => s + (v ?? 0), 0)
  let extra = left % missing
  return amounts.map(
    (v) => v ?? Math.floor(left / missing) + (extra-- > 0 ? 1 : 0),
  )
})
function interval(n: number) {
  return (
    Math.ceil((n * 85) / 100).toLocaleString() +
    "～" +
    (n * 2).toLocaleString() +
    " " +
    measure.value
  )
}
function outOfRange(i: number) {
  const target = job.value?.targets?.[i]
  const actual = job.value?.counts?.[i]
  return (
    target &&
    actual !== undefined &&
    (actual * 100 < 85 * target || actual > 2 * target)
  )
}
const invalid = computed(() => {
  if (
    (english.value &&
      pageMode.value &&
      (!Number.isInteger(Number(pages.value)) ||
        !Number.isInteger(Number(density.value)))) ||
    !Number.isInteger(goal.value)
  )
    return "篇幅请填写整数"
  if (!pageMode.value && total.value !== "" && goal.value < 100)
    return "全文目标至少为 100 " + measure.value
  if (
    english.value &&
    pageMode.value &&
    (!pages.value ||
      !density.value ||
      Number(pages.value) <= 0 ||
      Number(density.value) <= 0)
  )
    return "请填写页数和每页词数"
  if (
    distributed.value.some(
      (v) =>
        v !== null &&
        (!Number.isInteger(v) || v < 100 || v > (english.value ? 4000 : 7500)),
    )
  )
    return (
      "每章需分配 100 至 " +
      (english.value ? 4000 : 7500) +
      measure.value +
      "，请调整篇幅或拆章"
    )
  if (
    goal.value &&
    distributed.value.reduce<number>((s, v) => s + (v ?? 0), 0) !== goal.value
  )
    return "各章目标之和需等于全文目标"
  return ""
})
const running = computed(() => job.value?.state === "running" || job.value?.state === "queued")
const block = computed(() => blocks.value[selected.value])
const label = computed(() => {
  const j = job.value
  if (!j) return ""
  if (j.state === "queued") return "正在排队，尚未调用模型"
  if (running.value)
    return j.pause_requested
      ? "本章完成后暂停"
      : "正在写第 " + (j.completed + 1) + " 章"
  if (j.state === "waiting")
    return j.scenario === "auto" ? "已暂停" : "第 " + j.completed + " 章待确认"
  if (j.state === "failed" && j.error_code === "QUEUE_INTERRUPTED") return "排队中断，尚未调用模型，可重新排队"
  if (j.state === "failed")
    return (
      "第 " +
      (j.completed + 1) +
      " 章中断 · " +
      (j.error_code === "LENGTH_MISMATCH"
        ? "篇幅修订后仍超限，可从已保存进度重试"
        : j.error_code === "CITATION_MISMATCH"
          ? "引用超出本单元原文范围，可从已保存进度重试"
          : j.error_code === "PROSE_MISMATCH"
            ? "正文含选文过程或重复长句，可从已保存进度重试"
            : j.error_code)
    )
  return j.state === "succeeded" ? "初稿已完成" : "已取消"
})
let timer: number | undefined,
  closed = false
const config = () => ({ headers: { "If-Match": String(props.version) } })
async function sync() {
  window.clearTimeout(timer)
  try {
    const { data } = await api.get(path)
    if (closed || editing.value) return
    if (data.blocks.length && catalog.value?.version !== data.version) {
      const meta = (await api.get<Catalog>(base + "/editor")).data
      if (closed || editing.value) return
      if (meta.version !== data.version) {
        timer = window.setTimeout(sync, 500)
        return
      }
      catalog.value = meta
    }
    if (data.blocks.length !== blocks.value.length && !editing.value)
      selected.value = Math.max(0, data.blocks.length - 1)
    blocks.value = data.blocks
    emit("body", blocks.value.length > 0)
    job.value = data.job
    loaded.value = true
    error.value = ""
    emit("lock", running.value)
    if (data.version !== props.version && !props.dirty && !editing.value)
      emit("refresh", props.id)
  } catch (e) {
    error.value = errorText(e)
  } finally {
    if (!closed && (running.value || error.value))
      timer = window.setTimeout(sync, 3000)
  }
}
onMounted(sync)
watch(
  () => props.version,
  () => {
    if (!busy.value && !editing.value) sync()
  },
)
watch(editing, (v) => emit("editing", v))
onBeforeUnmount(() => {
  closed = true
  window.clearTimeout(timer)
  emit("lock", false)
  emit("editing", false)
})
async function authorize(p: Profile, url: string, data: object) {
  const profile = (await readSettings(props.user)).items.find(
    (x) => x.id === p.profile_id && x.revision === p.revision,
  )
  if (!profile) throw new Error("写作模型已变更，请检查模型设置")
  if (!closed)
    await withModel(props.user, profile, url, data, 30000, props.version)
}
function beginEdit() {
  text.value = block.value.text
  editing.value = true
}
async function run(action: string) {
  if (busy.value) return
  busy.value = true
  window.clearTimeout(timer)
  const j = job.value
  try {
    if (action === "start") {
      const options = {
        mode: mode.value,
        total_target: goal.value || null,
        chapter_targets: settings.value,
        review_units: reviewUnits.value,
      }
      const { data: p } = await api.post(path + "/preview", options, config())
      await ElMessageBox.confirm(
        "将发送选定论文的题录与原文片段、选定材料的用途与按单元检索的片段、研究方向、大纲和前文。共 " +
          p.chapters +
          " 章，分 " +
          p.units +
          " 个写作单元，含全文规划及有论文时的章节证据检查，正常完成最多调用 " +
          p.calls +
          " 次（含最多 " +
          p.revisions +
          " 次篇幅或引用修订" +
          (p.review_calls
            ? "，审查、改写与复查最多 " + p.review_calls + " 次"
            : "") +
          "），输入约 " +
          p.input_tokens +
          " tokens，输出合计最多 " +
          p.output_tokens +
          " tokens。",
        "确认生成初稿",
        { confirmButtonText: "开始生成", cancelButtonText: "取消" },
      )
      await authorize(p, path, {
        ...options,
        confirmed: true,
        preview_id: p.preview_id,
      })
    } else if (action === "save") {
      await api.put(
        path + "/chapters/" + (selected.value + 1),
        { text: text.value },
        config(),
      )
      editing.value = false
      ElMessage.success("章节已保存")
    } else if (j) {
      if (action === "cancel") {
        await ElMessageBox.confirm(
          "保留已完成的章节，当前请求仍可能计费。",
          "取消正文生成",
          { confirmButtonText: "取消生成", cancelButtonText: "返回" },
        )
        if (!closed)
          await api.post("/jobs/" + j.id + "/cancel", { attempt: j.attempt })
      } else {
        if (j.risk)
          await ElMessageBox.confirm(
            "上次调用结果未知，重新生成本章可能重复计费。",
            "确认重试",
          )
        const payload = {
          action,
          job_id: j.id,
          attempt: j.attempt,
          confirm_risk: j.risk,
        }
        if (action === "pause" || j.completed === j.total)
          await api.post(path + "/action", payload, config())
        else await authorize(j, path + "/action", payload)
      }
    }
  } catch (e) {
    if (e !== "cancel" && e !== "close")
      ElMessage.error(
        e instanceof Error && !("response" in e) ? e.message : errorText(e),
      )
  } finally {
    if (!closed) await sync()
    busy.value = false
  }
}
</script>
<template>
  <div v-if="ready || job || error" class="body-work" :aria-busy="busy">
    <h2>论文初稿</h2>
    <p v-if="job && !ready">
      下方保留了原大纲生成的内容。请核对文稿设置和大纲，资料有变化时请新建文稿生成。
    </p>
    <p v-if="error" role="alert">{{ error }}</p>
    <fieldset class="length-plan" v-if="loaded && !job" :disabled="busy">
      <legend>正文篇幅 · 可选</legend>
      <div class="tools">
        <label v-if="english"
          ><input type="checkbox" v-model="pageMode" />按页估算</label
        >
        <template v-if="english && pageMode">
          <label
            >正文页数
            <input
              type="number"
              min="1"
              v-model.number="pages"
              placeholder="12"
          /></label>
          <label
            >每页词数 <input type="number" min="1" v-model.number="density"
          /></label>
          <strong>约 {{ goal }} 词</strong>
        </template>
        <label v-else
          >全文目标（{{ measure }}）
          <input
            type="number"
            min="100"
            v-model.number="total"
            placeholder="自动"
        /></label>
      </div>
      <p>
        先分配指定章节，剩余篇幅由空白章节均分。设定目标后按目标的 85%～200%
        验收，超限时每个单元最多修订两次。
      </p>
      <p>
        {{
          english
            ? "英文按词统计，页数随版式、图表变化。"
            : "中文按汉字、英文单词和数字组统计。"
        }}标题、标点和数字引文编号不计入。
      </p>
      <details>
        <summary>逐章设置{{ measure }}数 · {{ chapters.length }} 章</summary>
        <label class="length-row" v-for="(ch, i) in chapters" :key="i">
          <span>{{ i + 1 }}　{{ ch.title }}</span>
          <input
            type="number"
            min="100"
            v-model.number="perChapter[i]"
            :placeholder="String(distributed[i] ?? '自动')"
          />
        </label>
      </details>
      <p v-if="invalid" role="alert">{{ invalid }}</p>
      <p v-else-if="goal" aria-live="polite">
        全文允许范围 {{ interval(goal) }}
      </p>
    </fieldset>
    <div v-if="loaded && !job" class="tools">
      <label
        ><input type="checkbox" v-model="reviewUnits" :disabled="busy" />
        逐段审查与自动修改（最多两轮）</label
      >
      <select v-model="mode" aria-label="生成方式" :disabled="busy">
        <option value="auto">全自动生成</option>
        <option value="chapter">逐章确认</option>
      </select>
      <button
        type="button"
        class="accent"
        :disabled="busy || dirty || !ready || !!invalid"
        @click="run('start')"
      >
        生成全文
      </button>
    </div>
    <template v-if="job">
      <p v-if="job.counts">
        已写 {{ job.counts.reduce((s, v) => s + v, 0) }} {{ measure }}
        <span v-if="job.targets?.length && job.targets.every(Boolean)">
          / 全文目标
          {{ job.targets.map((v) => v ?? 0).reduce((s, v) => s + v, 0) }}
          {{ measure }}</span
        >
      </p>
      <div class="progress">
        <strong aria-live="polite">{{ label }}</strong><progress
          :value="job.completed"
          :max="job.total"
        />{{ job.completed }} / {{ job.total }}
        <span v-if="job.units_total"
          >本章已保存 {{ job.units_completed }} /
          {{ job.units_total }} 个单元</span
        >
      </div>
      <div class="tools" v-if="!editing && job.state !== 'succeeded'">
        <template v-if="running">
          <button
            v-if="job.state === 'running' && job.scenario === 'auto' && !job.pause_requested"
            type="button"
            :disabled="busy"
            @click="run('pause')"
          >
            本章后暂停
          </button>
          <button type="button" :disabled="busy" @click="run('cancel')">
            取消生成
          </button>
        </template>
        <button
          v-else-if="job.state !== 'succeeded'"
          type="button"
          class="accent"
          :disabled="busy || dirty || !ready"
          @click="run(job.state === 'failed' ? 'retry' : 'continue')"
        >
          {{
            job.completed === job.total
              ? "确认完成"
              : job.state === "failed"
                ? "重试本章"
                : job.state === "waiting" && job.scenario === "chapter"
                  ? "确认并继续"
                  : "继续生成"
          }}
        </button>
      </div>
      <details v-if="job.plan" class="plan">
        <summary>
          全文写作计划 ·
          {{
            job.plan.source === "model"
              ? "按已确认大纲规划"
              : "已回退至大纲要点"
          }}
        </summary>
        <p>{{ job.plan.thesis }}</p>
        <p v-if="job.plan.terms.length">
          统一术语　{{ job.plan.terms.join(" · ") }}
        </p>
        <ol>
          <li v-for="(g, i) in job.plan.goals" :key="i">{{ g.objective }}</li>
        </ol>
      </details>
      <div class="paper" v-if="block">
        <nav aria-label="已生成章节">
          <button
            v-for="(b, i) in blocks"
            type="button"
            :key="i"
            :disabled="editing || busy"
            :aria-pressed="i === selected"
            @click="selected = i"
          >
            {{ i + 1 }}　{{ b.title }}
            <small v-if="job.counts">
              {{ job.counts[i] }}
              {{ job.targets?.[i] ? "/ " + job.targets[i] : "" }}
              {{ measure }}</small
            >
          </button>
        </nav>
        <article>
          <div class="tools">
            <h3>{{ block.title }}</h3>
            <small v-if="job.targets?.[selected]"
              >本章允许范围 {{ interval(Number(job.targets[selected]))
              }}<strong v-if="outOfRange(selected)">
                · 手动修改后已超出范围</strong
              ></small
            >
            <button
              v-if="!running && !editing"
              type="button"
              :disabled="busy || dirty || catalog?.version !== version"
              @click="beginEdit"
            >
              编辑本章
            </button>
          </div>
          <FrontMatterEditor
            v-if="!editing && catalog && !running"
            :key="catalog.version"
            :catalog="catalog" :base="base" :user="user"
            :disabled="busy || dirty || catalog.version !== version"
            :complete="blocks.length >= chapters.length"
            @busy="busy = $event" @changed="sync"
          />
          <ManuscriptVersions
            v-if="!editing && catalog"
            :base="base"
            :user="user"
            :version="version"
            :index="selected + 1"
            :title="block.title"
            :disabled="running || dirty || catalog.version !== version"
            :busy="busy"
            @busy="busy = $event"
            @changed="sync"
          />
          <ChapterEditor
            v-if="editing && catalog"
            :base="base"
            :index="selected + 1"
            :block="block"
            :catalog="catalog"
            :language="language"
            :numbers="numbers"
            @finish="finishEdit"
          />
          <template v-else-if="editing">
            <textarea
              v-model="text"
              maxlength="100000"
              aria-label="本章正文"
              :disabled="busy"
            ></textarea>
            <div class="tools">
              <button
                type="button"
                class="accent"
                :disabled="busy || !text.trim()"
                @click="run('save')"
              >
                保存本章</button
              ><button type="button" :disabled="busy" @click="editing = false">
                放弃本次修改
              </button>
            </div>
          </template>
          <p
            v-if="
              block.retrieval?.audit?.some(
                (u) => u.review?.status === 'pending',
              )
            "
            role="status"
          >
            生成时有
            {{
              block.retrieval.audit.filter(
                (u) => u.review?.status === "pending",
              ).length
            }}
            个单元需人工核对，展开下方「写作依据与审查」查看。
          </p>
          <template v-if="!editing && catalog">
            <ChapterView
              :block="block"
              :papers="catalog.papers"
              :numbers="numbers"
            />
            <details v-if="numbers.length" class="plan">
              <summary>全文参考文献 · {{ numbers.length }} 篇</summary>
              <p v-for="(id, i) in numbers" :key="id">
                [{{ i + 1 }}]
                {{ reference(catalog.references[id], catalog.style) }}
              </p>
            </details>
          </template>
          <p v-else-if="!editing" class="prose">{{ block.text }}</p>
          <details v-if="block.retrieval" class="plan">
            <summary>
              写作依据与审查 · 检索
              {{ Math.min(2, block.retrieval.queries.length) }} 轮 · 补充
              {{ block.retrieval.added }} 个片段
            </summary>
            <p v-if="block.retrieval.category">
              选材策略 · {{ strategies[block.retrieval.category] }}
            </p>
            <p v-if="block.summary">供后文参考的摘要　{{ block.summary }}</p>
            <p v-else-if="block.edited">
              本章已手改，后续生成使用修改后的正文节选。
            </p>
            <p v-else>模型未返回摘要，后续生成使用本章正文节选。</p>
            <ol>
              <li
                v-for="q in block.retrieval.requests?.length
                  ? block.retrieval.queries.slice(0, 1)
                  : block.retrieval.queries"
                :key="q"
              >
                {{ q }}
              </li>
              <li v-for="r in block.retrieval.requests" :key="r.query">
                {{ describeRequest(r) }}
              </li>
            </ol>
            <p>{{ reasons[block.retrieval.stop] }}</p>
            <template v-if="block.retrieval.audit">
              <p>
                本章候选 {{ block.retrieval.pool_size }} 个原文块，分
                {{ block.retrieval.audit.length }} 个单元写作
              </p>
              <ol>
                <li v-for="(unit, i) in block.retrieval.audit" :key="i">
                  {{ unit.topic }} · 参考片段
                  {{ unit.refs.join("、") || "无" }} · 生成时引用的论文
                  {{ unit.cited.map((n) => "[" + n + "]").join("、") || "无" }}
                  <details v-if="unit.review">
                    <summary>
                      生成时审查 ·
                      {{
                        unit.review.status === "revised"
                          ? "已修改并复查"
                          : unit.review.status === "passed"
                            ? "未发现问题"
                            : "保留初稿，需核对"
                      }}
                    </summary>
                    <p v-if="unit.review.reason">{{ unit.review.reason }}</p>
                    <p v-for="(issue, j) in unit.review.issues" :key="j">
                      本单元第 {{ issue.paragraph }} 段 · {{ issue.kind }} ·
                      {{ issue.reason }}<br />修改建议 · {{ issue.fix }}
                    </p>
                    <p
                      v-for="(issue, j) in unit.review.followup"
                      :key="'followup' + j"
                    >
                      第二轮 · 第 {{ issue.paragraph }} 段 · {{ issue.reason
                      }}<br />修改建议 · {{ issue.fix }}
                    </p>
                    <p
                      v-for="(issue, j) in unit.review.remaining"
                      :key="'recheck' + j"
                    >
                      候选稿复查 · 第 {{ issue.paragraph }} 段 ·
                      {{ issue.reason }}
                    </p>
                    <details v-if="unit.review.candidate">
                      <summary>对照候选稿（未通过复查，未写入正文）</summary>
                      <blockquote style="white-space: pre-wrap">
                        {{ unit.review.candidate }}
                      </blockquote>
                    </details>
                    <details v-if="unit.review.original">
                      <summary>查看修改前的单元</summary>
                      <blockquote style="white-space: pre-wrap">
                        {{ unit.review.original }}
                      </blockquote>
                    </details>
                  </details>
                  <details v-if="unit.materials?.length">
                    <summary>
                      生成时参考的个人材料 · {{ unit.materials.length }} 个片段
                    </summary>
                    <blockquote v-for="(m, j) in unit.materials" :key="j">
                      {{ m.source }} ·
                      {{
                        {
                          idea: "个人观点",
                          note: "研究笔记",
                          experiment: "实验记录",
                        }[m.role]
                      }}
                      · {{ m.name }} · 第 {{ m.revision }} 版 · {{ m.location }}
                      <p v-if="m.text">{{ m.text }}</p>
                      <p v-else>
                        {{ m.metric }}（{{ m.unit }}） ·
                        {{
                          m.cells
                            ?.map(
                              (c) =>
                                c.cell +
                                "=" +
                                (c.omitted ? "已略去" : (c.value ?? "空")),
                            )
                            .join("，")
                        }}
                      </p>
                    </blockquote>
                  </details>
                  <div v-else-if="unit.materials">
                    本单元未检索到相关个人材料
                  </div>
                  <div v-if="unit.pair">
                    待核对 · {{ pairKinds[unit.pair.kind] }} · 论文 [{{
                      unit.pair.papers.join("] 与 [")
                    }}]，对应片段
                    {{ unit.pair.refs.join("、") }}
                  </div>
                </li>
              </ol>
            </template>
          </details>
          <details v-if="block.evidence?.length">
            <summary>
              生成时参考的原文 ·
              {{ new Set(block.evidence.map((r) => r.paper)).size }} 篇论文 ·
              {{ block.evidence.length }} 个片段
            </summary>
            <blockquote v-for="(r, i) in block.evidence" :key="i">
              片段 {{ i + 1 }} · [{{ r.paper }}]
              {{
                [r.title, r.year, r.authors, r.doi, r.section]
                  .filter(Boolean)
                  .join(" · ")
              }}
              {{
                r.pages?.length
                  ? "第 " + r.pages.join("、") + " 页"
                  : r.page
                    ? "第 " + r.page + " 页"
                    : "段落 " + r.paragraph
              }}
              ·
              <strong v-if="r.excerpt">命中节选 </strong>{{ r.text }}
            </blockquote>
          </details>
        </article>
      </div>
    </template>
  </div>
</template>
<style scoped>
.plan {
  overflow-wrap: anywhere;
  line-height: 1.7;
  margin: 12px 0;
}
.plan summary {
  cursor: pointer;
  color: var(--primary, #176654);
}
.body-work h2 {
  font-size: 20px;
  font-weight: 650;
  margin: 4px 0 16px;
}
.body-work button,
.body-work select {
  border: 1px solid #cddfd9;
  border-radius: 7px;
  background: #fff;
  padding: 8px 14px;
  cursor: pointer;
  color: #215648;
}
.body-work button.accent {
  background: #19634f;
  color: white;
  border-color: #19634f;
}
.body-work button:disabled {
  opacity: 0.55;
  cursor: default;
}
.body-work nav button {
  border-color: transparent;
}
.body-work nav button[aria-pressed="true"] {
  background: #e0f1eb;
  color: #155643;
}
.body-work textarea {
  padding: 16px;
  border: 1px solid #9abbb0;
  border-radius: 8px;
}
.body-work {
  margin-top: 24px;
  padding-top: 12px;
  border-top: 2px solid #287463;
  min-width: 0;
}
.tools,
.progress {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  margin: 12px 0;
}
.tools h3 {
  flex: 1;
  margin: 0;
}
.tools select {
  width: auto;
}
.progress progress {
  flex: 1;
  min-width: 80px;
  accent-color: #24745d;
}
.paper {
  display: grid;
  grid-template-columns: minmax(130px, 24%) minmax(0, 1fr);
  gap: 20px;
  padding-top: 12px;
}
nav {
  display: flex;
  flex-direction: column;
  gap: 6px;
}
nav button {
  white-space: normal;
  text-align: left;
  overflow-wrap: anywhere;
  height: auto;
  padding: 10px;
  justify-content: flex-start;
}
nav button[aria-pressed="true"] {
  background: #e0f1eb;
  color: #155643;
}
.prose,
textarea {
  white-space: pre-wrap;
  line-height: 1.95;
  font-size: 16px;
  overflow-wrap: anywhere;
}
textarea {
  width: 100%;
  min-height: 46dvh;
  resize: vertical;
}
summary {
  cursor: pointer;
  color: #276757;
}
blockquote {
  margin: 12px 0;
  padding-left: 12px;
  border-left: 3px solid #afd1c7;
  overflow-wrap: anywhere;
  line-height: 1.7;
}
@media (max-width: 780px) {
  .paper {
    display: block;
  }
  nav {
    flex-direction: row;
    overflow: auto;
  }
  nav button {
    flex: 0 0 auto;
    max-width: 72%;
  }
}
.length-plan {
  min-width: 0;
  border: 1px solid #cbdad6;
  border-radius: 10px;
  margin: 14px 0;
  padding: 14px;
}
.length-plan legend {
  font-weight: 600;
  padding: 0 6px;
}
.length-plan input[type="number"] {
  width: 7rem;
  padding: 7px;
  border-radius: 6px;
  border: 1px solid #9dafad;
}
.length-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-top: 10px;
}
.length-row span {
  overflow-wrap: anywhere;
}
</style>
