<script setup lang="ts">
import {
  ref,
  computed,
  watch,
  onActivated,
  onDeactivated,
  onBeforeUnmount,
} from "vue"
import { ElDialog, ElMessage } from "element-plus"
import {
  Search,
  ExternalLink,
  BookOpen,
  BookmarkPlus,
  Sparkles,
  Telescope,
  SlidersHorizontal,
  Check,
  ArrowUpRight,
  LoaderCircle,
  LockKeyhole,
  ChevronDown,
} from "lucide-vue-next"
import { api, useLibrary, errorText, type Paper } from "../app/data"
import {
  readSettings,
  publicLink,
  host,
  hasKey,
  withModel,
  type Profile,
  type Saved,
} from "../app/models"
import {
  example,
  languages,
  names,
  sampleQuery,
  type Hit,
  type Query,
  type Results,
  type Payload,
  type Estimate,
  type Assessment,
} from "../app/discover"
defineEmits<{ settings: []; read: [paper: Paper] }>()
const db = useLibrary(),
  user = db.user!.id
const question = ref(""),
  natural = ref(false),
  expanded = ref("")
const form = ref<Query>({
  query: db.demo ? sampleQuery : "",
  sources: ["openalex", "arxiv"],
  year_range: [null, null],
  language: "all",
  limit: 20,
})
const active = ref<Query>(),
  results = ref<Results>(),
  loading = ref(false),
  failure = ref("")
const rows = computed(() => results.value?.items || [])
const order = ref("relevance")
const ranked = ref<Hit[]>()
const ranking = ref(false)
async function rank() {
  if (ranked.value || !active.value || !rows.value.length || db.demo) return
  const request = serial
  ranking.value = true
  try {
    const items = rows.value
    const { data } = await api.post<{ order: number[] }>("/search/rank", {
      query: expanded.value || active.value.query, items,
    }, {timeout: 90000})
    if (request === serial) ranked.value = data.order.map(i => items[i])
  } catch (e) {
    if (request !== serial) return
    if (order.value === "vector") order.value = "relevance"
    ElMessage.warning(errorText(e))
  } finally {
    if (request === serial) ranking.value = false
  }
}
watch(() => order.value, value => {
  if (value === "vector") void rank()
})
const sorted = computed(() => {
  if (order.value === "vector" && ranked.value) return ranked.value
  if (order.value === "year")
    return [...rows.value].sort((a, b) => (b.year || 0) - (a.year || 0))
  if (order.value === "citation")
    return [...rows.value].sort(
      (a, b) => (b.citation_count ?? -1) - (a.citation_count ?? -1),
    )
  return rows.value
})
const selected = ref<string[]>([]),
  expandedRows = ref<string[]>([])
const checked = computed(() =>
  rows.value.filter((hit) => selected.value.includes(hit.ticket)),
)
const chosen = ref(10)
const scope = computed(() =>
  checked.value.length
    ? checked.value
    : (ranked.value || rows.value).slice(
        0,
        Math.min(50, Math.max(1, Math.floor(+chosen.value || 1))),
      ),
)
const range = computed(() =>
  checked.value.length
    ? "勾选的 " + checked.value.length + " 篇"
    : (ranked.value ? "语义相关性前 " : "检索相关性前 ") + scope.value.length + " 篇",
)
const responses = ref<Record<string, Assessment>>({}),
  saved = ref<Record<string, Saved>>({}),
  errors = ref<Record<string, string>>({})
const adding = ref(""),
  profile = ref<Profile>(),
  modelError = ref(""),
  modelBusy = ref(false),
  lastEstimate = ref<Estimate>()
const enabled = computed(() => profile.value && hasKey(user, profile.value))
const preview = ref<{
  payload: Payload
  estimate: Estimate
  model: Profile
  range: string
}>()
const confirming = ref(false)
const running = computed(
  () => loading.value || modelBusy.value || ranking.value || !!adding.value,
)
const external = computed(
  () =>
    "https://scholar.google.com/scholar?q=" +
    encodeURIComponent(natural.value ? question.value : form.value.query),
)
const langTitle = computed(
  () => active.value && languages[active.value.language],
)
const allFailed = computed(() =>
  results.value?.statuses.every((x) => x.status !== "ok"),
)
const incomplete = computed(
  () => results.value?.statuses.some((x) => x.status !== "ok") ?? false,
)
let serial = 0,
  activation = 0,
  live = true,
  alive = true
onActivated(async () => {
  live = true
  const current = ++activation
  if (db.demo) {
    if (!results.value) search()
    return
  }
  profile.value = undefined
  if (!modelBusy.value && !lastEstimate.value) modelError.value = ""
  try {
    const data = await readSettings(user)
    if (!live || current !== activation) return
    const id = data.bindings.search || data.main_profile_id
    profile.value = data.items.find((p) => p.id === id && p.tested)
  } catch (e) {
    if (live && current === activation) modelError.value = errorText(e)
  }
})
onDeactivated(() => {
  live = false
  preview.value = undefined
  confirming.value = false
})
onBeforeUnmount(() => {
  live = false
  alive = false
  serial++
})
watch(
  [scope, question, natural, form],
  () => {
    preview.value = undefined
    confirming.value = false
  },
  { deep: true },
)
function settingsQuery(): Query {
  const a = form.value
  return {
    query: a.query.trim(),
    year_range: [a.year_range[0] || null, a.year_range[1] || null],
    sources: [...a.sources],
    limit: a.limit,
    language: a.language,
  }
}
async function search() {
  if (modelBusy.value || adding.value) return
  const args = settingsQuery()
  if (!args.query || !args.sources.length)
    return ElMessage.warning("请输入关键词并至少选择一个来源")
  const [lo, hi] = args.year_range
  if (lo && hi && lo > hi) return ElMessage.warning("起始年份不能晚于截止年份")
  const request = ++serial
  ranked.value = undefined
  ranking.value = false
  order.value = "relevance"
  preview.value = undefined
  failure.value = ""
  loading.value = true
  responses.value = {}
  selected.value = []
  expandedRows.value = []
  results.value = undefined
  active.value = args
  try {
    const data = db.demo
      ? example(args)
      : (await api.post<Results>("/search", args, { timeout: 65000 })).data
    if (request === serial) results.value = data
  } catch (e) {
    if (request === serial) failure.value = "检索失败，" + errorText(e)
  } finally {
    if (request === serial) loading.value = false
  }
}
function clearPreview() {
  preview.value = undefined
  confirming.value = false
}
async function prepare(kind: Payload["kind"]) {
  if (!live || running.value) return
  const current = activation
  const model = profile.value
  if (!enabled.value || !model) {
    modelError.value = "请先在模型设置中指定模型并填写 API Key。已保留当前选择。"
    return
  }
  const query = (
    kind === "expand"
      ? question.value
      : expanded.value || active.value?.query || ""
  ).trim()
  if (kind === "screen" && !checked.value.length && !db.demo) {
    const request = serial
    await rank()
    if (!live || current !== activation || request !== serial) return
    if (!ranked.value) {
      modelError.value = "语义排序不可用，请手动勾选要筛选的论文。"
      return
    }
  }
  const items = kind === "screen" ? scope.value : []
  if (!query || (kind === "screen" && !items.length)) return
  modelError.value = ""
  clearPreview()
  modelBusy.value = true
  const payload = {
    kind,
    query,
    items,
    profile_id: model.id,
    revision: model.revision,
  }
  try {
    const { data } = await api.post<Estimate>("/search/preview", payload)
    // 离开过页面的预览失效，已经发出的付费请求仍由缓存页面接收。
    if (!live || current !== activation) return
    preview.value = {
      payload,
      estimate: data,
      model,
      range: kind === "expand" ? "研究问题与检索条件" : range.value,
    }
  } catch (e) {
    if (live && current === activation) modelError.value = errorText(e)
  } finally {
    modelBusy.value = false
  }
  if (kind === "expand" && preview.value) launch()
}
function launch() {
  if (preview.value?.estimate.requires_confirmation) confirming.value = true
  else execute(false)
}
async function execute(confirmed: boolean) {
  if (!preview.value || modelBusy.value || !live || !alive) return
  const { model, payload, estimate } = preview.value
  if (estimate.requires_confirmation && !confirmed) return
  clearPreview()
  modelBusy.value = true
  lastEstimate.value = estimate
  modelError.value = ""
  const data = { ...payload, preview_id: estimate.preview_id, confirmed }
  try {
    if (payload.kind === "expand") {
      const res = await withModel<
        Pick<Query, "query" | "year_range" | "language">
      >(user, model, "/search/expand", data)
      if (!alive) return
      form.value = {
        ...form.value,
        query: res.query,
        year_range: res.year_range || [null, null],
        language: res.language || "all",
      }
      natural.value = false
      expanded.value = payload.query
      modelBusy.value = false
      await search()
    } else {
      const res = await withModel<{ items: Assessment[] }>(
        user,
        model,
        "/search/screen",
        data,
      )
      if (!alive) return
      const values: Record<string, Assessment> = {}
      for (const row of res.items) {
        const item = payload.items[row.index]
        if (item) values[item.ticket] = row
      }
      responses.value = values
      if (!Object.keys(values).length)
        modelError.value = "模型未返回可用判断，保留原检索结果。"
    }
  } catch (e) {
    modelError.value = errorText(e)
  } finally {
    modelBusy.value = false
  }
}
function savedPaper(hit: Hit) {
  const p = saved.value[hit.ticket]?.paper
  return p && (db.papers.find((x) => x.id === p.id) || p)
}
async function collect(items: Hit[]) {
  if (running.value) return
  const batch = items.filter((x) => !savedPaper(x))
  if (!batch.length) return
  const duplicate = batch.find(
    (x) =>
      x.possible_duplicate ||
      db.papers.some(
        (p) =>
          p.title.trim().toLowerCase() === x.title.trim().toLowerCase() &&
          (!p.doi || p.doi !== x.doi),
      ),
  )
  if (
    duplicate &&
    !window.confirm(
      "“" +
        duplicate.title +
        "” 等题录可能与已有论文重名。仅标识匹配时才会合并，继续收藏吗？",
    )
  )
    return
  for (const item of batch) {
    if (!live) break
    adding.value = item.ticket
    errors.value[item.ticket] = ""
    try {
      if (db.demo) {
        const paper = await db.save({
          title: item.title,
          authors: item.authors.join(", "),
          year: item.year || undefined,
        })
        paper.abstract = item.abstract || ""
        saved.value[item.ticket] = {
          paper,
          download_status: "metadata",
          message: "演示题录已保存，未下载全文",
        }
      } else {
        saved.value[item.ticket] = (
          await api.post<Saved>("/search/save", item, { timeout: 90000 })
        ).data
      }
    } catch (e) {
      errors.value[item.ticket] = errorText(e)
    }
  }
  adding.value = ""
  if (!db.demo && db.user?.id === user) await db.reload()
}
function toggleAbstract(id: string) {
  expandedRows.value = expandedRows.value.includes(id)
    ? expandedRows.value.filter((x) => x !== id)
    : [...expandedRows.value, id]
}
function links(hit: Hit) {
  return [
    ...new Set(
      [hit.landing_url, ...hit.links, hit.open_pdf_url]
        .map(publicLink)
        .filter(Boolean),
    ),
  ]
}
const tips = [
  "retrieval augmented generation",
  "multimodal learning",
  "图神经网络",
]
function regenerate() {
  natural.value = true
  question.value = expanded.value
}
function tryTip(tip: string) {
  form.value.query = tip
  expanded.value = ""
  search()
}
</script>
<template>
  <main class="discover">
    <div class="heading">
      <h1>论文检索</h1>
      <button
        class="model-link"
        @click="$emit('settings')"
        :disabled="modelBusy"
      >
        <component :is="enabled ? SlidersHorizontal : LockKeyhole" />
        {{
          profile
            ? profile.model +
              " · " +
              host(profile.base_url) +
              (enabled ? "" : " · 待填写 API Key")
            : "模型设置"
        }}
      </button>
    </div>
    <form
      class="finder"
      @submit.prevent="natural ? prepare('expand') : search()"
    >
      <div class="tabs">
        <button
          type="button"
          :class="{ current: !natural }"
          :disabled="running"
          @click="natural = false"
        >
          <Search />关键词检索
        </button>
        <button
          type="button"
          :class="{ current: natural }"
          :disabled="running"
          @click="natural = true"
        >
          <Sparkles />智能检索
        </button>
        <a
          v-if="(natural ? question : form.query).trim()"
          :href="external"
          target="_blank"
          rel="noreferrer noopener"
          >Google 学术<ArrowUpRight
        /></a>
      </div>
      <fieldset :disabled="modelBusy || !!adding">
        <div class="querybox">
          <input
            v-if="!natural"
            v-model="form.query"
            required
            maxlength="1000"
            aria-label="检索关键词"
            placeholder="输入中文或英文关键词"
          />
          <input
            v-else
            v-model="question"
            required
            maxlength="1000"
            aria-label="研究问题"
            placeholder="描述研究问题，例如，如何提高检索增强生成的准确率？"
          />
          <button class="primary">
            <component :is="natural ? Sparkles : Search" />{{
              natural ? "扩词并搜索" : active ? "重新搜索" : "搜索"
            }}
          </button>
        </div>
        <div class="constraints">
          <label v-for="(name, id) in names" :key="id"
            ><input type="checkbox" v-model="form.sources" :value="id" />{{
              name
            }}</label
          >
          <div v-if="!natural" class="years">
            <input
              type="number"
              min="1"
              max="9999"
              placeholder="起始年"
              v-model.number="form.year_range[0]"
              aria-label="起始年份"
            />
            <span>至</span>
            <input
              type="number"
              min="1"
              max="9999"
              placeholder="截止年"
              v-model.number="form.year_range[1]"
              aria-label="截止年份"
            />
          </div>
          <select v-if="!natural" v-model="form.language" aria-label="语言">
            <option v-for="(name, id) in languages" :key="id" :value="id">
              {{ name }}
            </option>
          </select>
          <label
            >最多<input
              type="number"
              required
              min="1"
              max="50"
              v-model.number="form.limit"
              aria-label="结果上限"
            />篇</label
          >
        </div>
      </fieldset>
      <p v-if="natural" class="fine">
        模型将根据研究问题生成关键词、年份和语言条件，并自动搜索。调用可能产生费用。
      </p>
      <p v-else-if="expanded" class="fine">
        研究问题　{{ expanded }}　修改条件后重新搜索不会调用模型。
        <button
          type="button"
          :disabled="running"
          @click="regenerate"
        >
          重新生成检索词
        </button>
      </p>
      <p v-if="db.demo" class="fine">
        演示模式仅搜索本地虚构样例，未连接外部来源和在线模型。
      </p>
    </form>
    <p v-if="modelError" role="alert" class="issue">
      {{ modelError }} <button @click="$emit('settings')">检查模型设置</button>
    </p>
    <p v-if="lastEstimate" class="fine">
      上次调用预估
      {{ lastEstimate.estimated_tokens }} Token，实际用量以服务商为准。
    </p>
    <div v-if="active" class="scope" aria-live="polite">
      <span
        >本次检索　{{ active.query }} · {{ active.year_range[0] || "不限" }} 至
        {{ active.year_range[1] || "不限" }} · {{ langTitle }} · 最多
        {{ active.limit }} 篇</span
      >
      <span
        v-for="s in results?.statuses"
        :key="s.source"
        class="status"
        :class="{ missing: s.status !== 'ok' }"
        >{{ names[s.source] }}
        {{ s.status === "ok" ? s.count + " 篇" : s.message || "未完成" }}</span
      >
    </div>
    <div v-if="loading" class="empty" role="status">
      <LoaderCircle class="animate-spin motion-reduce:animate-none" />正在检索
      {{ active?.sources.map((s) => names[s]).join(" 和 ") }} …
    </div>
    <div v-else-if="failure || allFailed" class="empty" role="alert">
      {{ failure || "检索失败，所有来源均未完成"
      }}<button @click="search">重新搜索</button>
    </div>
    <div v-else-if="!rows.length" class="empty">
      <Telescope />
      <strong>{{
        active
          ? incomplete
            ? "部分来源未完成，当前没有可显示的结果"
            : "本次检索范围内没有匹配结果"
          : "在 OpenAlex 和 arXiv 查找论文"
      }}</strong>
      <p>
        {{
          active
            ? incomplete
              ? "未完成的来源可能还有匹配论文，请稍后重试或检查来源状态。"
              : "试试缩短关键词，或放宽年份、语言限制。"
            : "关键词检索无需 API Key。保存到我的论文时会尝试获取公开全文。"
        }}
      </p>
      <div v-if="!natural" class="suggestions">
        <button
          v-for="tip in tips"
          :key="tip"
          @click="tryTip(tip)"
        >
          {{ tip }}<ArrowUpRight />
        </button>
      </div>
    </div>
    <template v-else>
      <div class="result-bar">
        <strong>{{ rows.length }} 篇论文</strong>
        <select v-model="order" aria-label="排序" :disabled="running">
          <option value="relevance">检索相关性</option>
          <option v-if="!db.demo" value="vector">语义相关性</option>
          <option value="year">发表时间</option>
          <option value="citation">引用次数</option>
        </select>
        <div class="grow"></div>
        <button
          v-if="selected.length"
          class="outline-btn"
          :disabled="running || !checked.some((x) => !savedPaper(x))"
          @click="collect(checked)"
        >
          <BookmarkPlus />收藏所选 {{ selected.length }} 篇
        </button>
        <label v-else
          >{{ db.demo ? "相关性前" : "语义相关性前" }}
          <input
            type="number"
            min="1"
            max="50"
            v-model.number="chosen"
            :disabled="running"
            aria-label="筛选篇数"
          />
          篇</label
        >
        <button
          class="ai-btn"
          :disabled="
            running ||
            (!selected.length &&
              (!Number.isInteger(chosen) || chosen < 1 || chosen > 50))
          "
          @click="prepare('screen')"
        >
          <Sparkles />{{ ranking ? "语义排序中…" : modelBusy ? "处理中…" : "AI 智能筛选" }}
        </button>
      </div>
      <section
        v-if="preview && preview.payload.kind === 'screen'"
        class="review"
      >
        <b
          >{{ preview.range }} · {{ preview.model.model }} ·
          {{ host(preview.model.base_url) }}</b
        >
        <p>
          将发送检索问题及所选标题、摘要。预计输入
          {{ preview.estimate.input_tokens }}，输出
          {{ preview.estimate.output_tokens }}，合计
          {{ preview.estimate.estimated_tokens }} Token，暂无价格信息。
        </p>
        <details>
          <summary>查看待分析论文</summary>
          <p v-for="item in preview.payload.items" :key="item.ticket">
            {{ item.title }}
          </p>
        </details>
        <div class="flex gap-2 mt-3">
          <button class="primary" @click="launch">开始筛选</button
          ><button class="outline-btn" @click="clearPreview">取消</button>
        </div>
      </section>
      <p v-if="Object.keys(responses).length" class="fine">
        本次已分析
        {{ Object.keys(responses).length }} 篇，仅依据题名和可用摘要。
      </p>
      <article v-for="hit in sorted" :key="hit.ticket">
        <input
          type="checkbox"
          :aria-label="'勾选 ' + hit.title"
          :value="hit.ticket"
          v-model="selected"
          :disabled="running"
        />
        <div class="record">
          <div class="facts">
            <b>{{ names[hit.source] }}</b><span>{{
              hit.year || "年份未知"
            }}</span>
            <span>引用 {{ hit.citation_count ?? "暂无数据" }}</span>
            <span v-if="hit.possible_duplicate" class="warn">可能重名</span>
            <span v-if="hit.open_pdf_url" class="pdf-link">开放 PDF</span>
          </div>
          <h2>{{ hit.title }}</h2>
          <p class="authors">{{ hit.authors.join(", ") || "作者未知" }}</p>
          <p
            class="summary"
            :class="{ short: !expandedRows.includes(hit.ticket) }"
          >
            {{ hit.abstract || "来源未提供摘要" }}
          </p>
          <div class="actions">
            <button
              v-if="hit.abstract"
              :aria-expanded="expandedRows.includes(hit.ticket)"
              @click="toggleAbstract(hit.ticket)"
            >
              {{ expandedRows.includes(hit.ticket) ? "收起摘要" : "查看摘要"
              }}<ChevronDown />
            </button>
            <a
              v-for="url in links(hit)"
              :key="url"
              target="_blank"
              rel="noopener noreferrer"
              :href="url"
              >{{ url === publicLink(hit.open_pdf_url) ? "PDF" : host(url)
              }}<ExternalLink
            /></a>
          </div>
          <p v-if="responses[hit.ticket]" class="review">
            <b
              >{{ responses[hit.ticket].relevance || "暂无法判断" }} ·
              {{ hit.abstract ? "依据题名与摘要" : "仅依据标题" }}</b
            >　{{ responses[hit.ticket].reason || "暂无法判断" }}
          </p>
          <p v-if="saved[hit.ticket]" role="status" class="fine">
            {{ saved[hit.ticket].message }}
          </p>
          <p v-if="errors[hit.ticket]" role="alert" class="error">
            {{ errors[hit.ticket] }}
          </p>
        </div>
        <button
          v-if="!savedPaper(hit)"
          class="outline-btn"
          :disabled="running"
          @click="collect([hit])"
        >
          <BookmarkPlus />{{ adding === hit.ticket ? "获取中…" : "保存到我的论文" }}
        </button>
        <div v-else class="collected">
          <span><Check />已入库</span
          ><button @click="$emit('read', savedPaper(hit)!)">
            <BookOpen />{{
              savedPaper(hit)?.current_version_id ? "阅读全文" : "补传 PDF"
            }}
          </button>
        </div>
      </article>
    </template>
    <ElDialog
      :model-value="confirming"
      title="确认模型费用"
      width="min(460px,94vw)"
      @close="clearPreview"
    >
      <section v-if="preview" class="fields wrap-anywhere">
        <strong
          >{{ preview.model.model }} ·
          {{ host(preview.model.base_url) }}</strong
        >
        <p>
          {{ preview.range }}，预计输入
          {{ preview.estimate.input_tokens }}、输出
          {{ preview.estimate.output_tokens }}，合计
          {{ preview.estimate.estimated_tokens }} Token。
        </p>
        <p>
          预计用量超过个人提醒阈值。暂无价格信息，实际费用以服务商结算为准。
        </p>
        <div class="flex gap-3 justify-end">
          <button class="outline-btn" @click="clearPreview">取消</button
          ><button class="primary" @click="execute(true)">确认调用</button>
        </div>
      </section>
    </ElDialog>
  </main>
</template>
<style scoped>
.discover {
  max-width: 1380px;
  --note: #556973;
  overflow-wrap: anywhere;
}
.finder {
  margin-top: 24px;
}
.tabs,
.tabs button,
.model-link,
.discover a,
.constraints,
.constraints label,
.years,
.scope,
.result-bar,
.facts,
.actions,
.actions button,
.suggestions,
.suggestions button,
.collected span,
.collected button,
.ai-btn {
  display: flex;
  align-items: center;
  gap: 7px;
}
.tabs,
.constraints,
.scope,
.result-bar,
.facts,
.actions,
.suggestions {
  flex-wrap: wrap;
}
.tabs {
  gap: 20px;
  color: var(--note);
  font-weight: 550;
}
.tabs button {
  padding: 8px 1px 10px;
  border-bottom: 2px solid transparent;
}
.tabs .current {
  color: var(--pine);
  border-color: var(--pine);
}
.tabs a {
  margin-left: auto;
  font-weight: 400;
}
.model-link,
.tabs a,
.constraints,
.fine,
.scope,
.actions,
.authors,
.issue,
.collected {
  font-size: 13px;
  color: var(--note);
}
.model-link,
.actions a,
.actions button,
.fine button,
.issue button,
.collected button {
  color: var(--pine);
}
.actions button:hover,
.discover a:hover {
  text-decoration: underline;
}
a svg.lucide,
.actions svg.lucide,
.collected svg.lucide {
  width: 14px;
  height: 14px;
}
.querybox {
  display: flex;
  align-items: center;
  padding: 7px 8px 7px 18px;
  border: 1px solid #a1bcb5;
  border-radius: 10px;
  gap: 10px;
  margin: 12px 0 14px;
}
.querybox:focus-within {
  border-color: var(--pine);
  box-shadow: 0 0 0 3px #e6f3ef;
}
.querybox input {
  min-width: 0;
  flex: 1;
  outline: none;
  font-size: 16px;
}
.querybox .primary {
  min-width: 108px;
  min-height: 42px;
}
input[type="checkbox"] {
  width: 16px;
  height: 16px;
  accent-color: var(--pine);
  cursor: pointer;
  flex-shrink: 0;
}
input[type="number"],
select {
  border: 1px solid #dbe2e1;
  padding: 5px 7px;
  border-radius: 6px;
  background: white;
  color: #34484d;
  font-size: 13px;
}
input[type="number"] {
  width: 60px;
}
.years input {
  width: 82px;
}
.constraints {
  gap: 10px 18px;
}
.fine,
.issue {
  margin-top: 14px;
  line-height: 1.7;
}
.scope {
  gap: 8px 16px;
  margin: 24px 0 0;
  padding: 13px 0;
  border-block: 1px solid var(--line);
}
.scope > span:first-child {
  margin-right: auto;
}
.empty {
  text-align: center;
}
.empty strong {
  font-size: 19px;
  color: #293d43;
}
.suggestions {
  justify-content: center;
  gap: 12px 20px;
  font-size: 13px;
}
.result-bar {
  padding: 18px 0 16px;
  gap: 10px 14px;
}
.result-bar > strong {
  font-size: 17px;
}
.result-bar > label {
  color: var(--note);
  font-size: 13px;
}
.ai-btn {
  padding: 9px 13px;
  background: #e3f3ef;
  color: #11584f;
  font-weight: 600;
  border-radius: 8px;
}
.ai-btn:hover {
  background: #d5efe7;
}
.review,
.issue {
  background: #f0f8f6;
  border-radius: 8px;
  line-height: 1.85;
  padding: 15px;
  font-size: 13px;
  color: #20594d;
}
.review summary {
  cursor: pointer;
  font-weight: 600;
}
.issue,
.warn {
  color: #92501f;
}
.issue {
  background: #fff6e6;
}
article {
  display: grid;
  grid-template-columns: 16px minmax(0, 1fr) auto;
  gap: 16px;
  padding: 24px 0;
  border-top: 1px solid var(--line);
}
article > input {
  margin-top: 2px;
}
.facts {
  gap: 5px 14px;
  color: var(--note);
  font-size: 12px;
}
.facts b {
  color: var(--pine);
}
.pdf-link {
  color: #3c7089;
}
.record h2 {
  font-size: 18px;
  font-weight: 620;
  margin: 7px 0 3px;
  line-height: 1.4;
}
.summary {
  color: #41565e;
  line-height: 1.65;
  margin: 10px 0 12px;
}
.short {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.actions {
  gap: 9px 18px;
}
article > .outline-btn,
.collected {
  align-self: start;
  justify-self: end;
  font-size: 13px;
  margin-top: 22px;
}
.collected span {
  margin-bottom: 8px;
}
.record .review {
  margin-top: 12px;
}
@media (max-width: 970px) {
  article {
    grid-template-columns: 16px minmax(0, 1fr);
    gap: 12px;
  }
  article > .outline-btn,
  .collected {
    grid-column: 2;
    justify-self: start;
    margin-top: 0;
  }
  .collected {
    display: flex;
    align-items: center;
    gap: 16px;
  }
  .collected span {
    margin: 0;
  }
}
@media (max-width: 660px) {
  .tabs {
    gap: 10px;
    font-size: 13px;
  }
  .tabs a {
    font-size: 12px;
  }
  .tabs svg.lucide {
    display: none;
  }
  .querybox {
    padding: 6px 6px 6px 11px;
  }
  .querybox .primary {
    min-width: auto;
    min-height: 37px;
  }
  .querybox .primary svg {
    display: none;
  }
  .constraints {
    gap: 10px;
  }
  .years input {
    width: 69px;
    padding: 5px;
  }
  .record h2 {
    font-size: 16px;
  }
  .result-bar {
    gap: 10px;
  }
  .result-bar .grow {
    flex-basis: 100%;
    height: 0;
  }
  .empty {
    padding: 40px 0;
  }
  .empty strong {
    font-size: 16px;
  }
}
</style>
