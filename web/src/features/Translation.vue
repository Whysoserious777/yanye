<script setup lang="ts">
import OriginalFigure from "./OriginalFigure.vue"
import { groupPages, type Row } from "./pages"
import { defineAsyncComponent } from "vue"
import { ref, computed, onBeforeUnmount, watch, nextTick } from "vue"
import { ElDialog } from "element-plus"
import { Languages, Download } from "lucide-vue-next"
import { api, errorText, useLibrary } from "../app/data"
import {
  readSettings,
  hasKey,
  withModel,
  host,
  type Profile,
} from "../app/models"

const TranslatedText = defineAsyncComponent(
  () => import("./TranslatedText.vue"),
)
const props = defineProps<{
  version: string
  fromTask?: boolean
  pageCount?: number
}>()
const emit = defineEmits<{ jump: [number]; opened: [] }>()
const db = useLibrary()
const user = db.user!.id
const path = "/versions/" + props.version + "/translation"
type Job = {
  id: string
  attempt: number
  completed: number
  first: number
  last: number
  state: string
  error_code: string | null
}
type Result = {
  title: string
  completed: number
  total: number
  items: Row[]
  jobs: Job[]
}
type Quote = {
  input_tokens: number
  output_tokens: number
  requires_confirmation: boolean
  calls: number
  preview_id: string
  risk: boolean
}
const data = ref<Result>(),
  show = ref(false),
  busy = ref(false),
  error = ref(""),
  mode = ref("all"),
  first = ref(1),
  last = ref(1)
const model = ref<Profile>(),
  quote = ref<Quote>()
const submitted = ref<{ id: string; calls: number }>()
const running = computed(() =>
  data.value?.jobs.find((j) => j.state === "running"),
)
const rows = computed(
  () => data.value?.items.slice(first.value - 1, last.value) || [],
)
const limit = ref(32768)
const hasText = computed(
  () =>
    rows.value.some((r) => r.text && !r.preserved) ||
    (rows.value.length > 0 && rows.value.every((r) => r.text)),
)
const currentPage = ref(1),
  draft = ref("1"),
  zoom = ref(100)
const scrollBox = ref<HTMLElement>()
const pages = computed(() =>
  groupPages(rows.value, mode.value === "all", props.pageCount),
)
const position = computed(() =>
  pages.value.findIndex((g) => g.page === currentPage.value),
)
function go(n: number) {
  const index = pages.value.findIndex((g) => g.page === n)
  const box = scrollBox.value
  if (box && index >= 0) {
    const sheet = box.children[index] as HTMLElement
    box.scrollTop = sheet.offsetTop - 16
    currentPage.value = n
  }
  draft.value = String(currentPage.value)
}
function track() {
  const box = scrollBox.value
  if (!box) return
  let a = 0,
    b = box.children.length
  while (a + 1 < b) {
    const mid = (a + b) >> 1
    if (
      (box.children[mid] as HTMLElement).offsetTop <=
      box.scrollTop + box.clientHeight * 0.25
    )
      a = mid
    else b = mid
  }
  const n = pages.value[a]?.page
  if (n !== undefined && currentPage.value !== n) {
    currentPage.value = n
    draft.value = String(n)
  }
}
watch([mode, first, last, show, hasText], async () => {
  await nextTick()
  go(pages.value[0]?.page ?? 1)
})
async function resize(delta: number) {
  const n = currentPage.value
  zoom.value += delta
  await nextTick()
  go(n)
}
const complete = computed(
  () => rows.value.length > 0 && rows.value.every((r) => r.text),
)
const percent = computed(() =>
  rows.value.length
    ? Math.floor(
        (100 * rows.value.filter((r) => r.text).length) / rows.value.length,
      )
    : 0,
)
const runningLabel = computed(() => {
  const job = running.value
  if (!job) return ""
  return job.first === 1 && job.last === data.value?.total
    ? "正在翻译全文"
    : `正在翻译第 ${job.first}–${job.last} 段`
})
const chapters = computed(
  () => data.value?.items.filter((r) => r.heading) || [],
)
const ready = computed(() => model.value && hasKey(user, model.value))
const prior = computed(() =>
  data.value?.jobs.find(
    (j) => j.first === first.value && j.last === last.value,
  ),
)
let timer = 0,
  epoch = 0,
  failures = 0
function backoff() {
  failures = Math.min(failures + 1, 3)
  return 2500 * 2 ** (failures - 1)
}
function later(fn: () => void, delay: number) {
  window.clearTimeout(timer)
  timer = window.setTimeout(fn, delay)
}
function choose() {
  quote.value = undefined
  error.value = ""
  if (!data.value || mode.value === "custom") return
  first.value = Number(mode.value) || 1
  last.value = data.value.total
  if (mode.value !== "all") {
    const prefix = data.value.items[first.value - 1].section
    const next = data.value.items
      .slice(first.value)
      .find((r) => r.heading && !r.section.startsWith(prefix + " / "))
    if (next) last.value = next.number - 1
  }
}
function stop() {
  epoch++
  window.clearTimeout(timer)
  failures = 0
  quote.value = undefined
}
onBeforeUnmount(stop)
async function load(initial = false) {
  const current = ++epoch
  window.clearTimeout(timer)
  try {
    const result = (await api.get<Result>(path)).data
    if (current !== epoch) return
    data.value = result
    error.value = ""
    failures = 0
    if (initial) {
      mode.value = "all"
      choose()
      const j = running.value ?? result.jobs[0]
      if (
        j &&
        !props.fromTask &&
        result.completed < result.total &&
        (j.first !== 1 || j.last !== result.total)
      ) {
        mode.value = "custom"
        first.value = j.first
        last.value = j.last
      }
    }
    if (running.value) later(poll, 2500)
  } catch (e) {
    if (current !== epoch) return
    error.value = errorText(e)
    // 单次失败后继续重试，避免后台任务仍在进行而界面停止更新。
    if (show.value) later(() => load(initial), backoff())
  }
}
async function poll() {
  const job = running.value
  if (!job || !show.value) return
  const current = epoch
  try {
    const status = (await api.get<Job>("/jobs/" + job.id)).data
    if (current !== epoch) return
    error.value = ""
    failures = 0
    if (status.state !== "running" || status.completed !== job.completed)
      await load()
    else later(poll, 2500)
  } catch (e) {
    if (current !== epoch) return
    error.value = errorText(e)
    if (show.value) later(poll, backoff())
  }
}
async function open() {
  const wasOpen = show.value
  stop()
  show.value = true
  if (!wasOpen) emit("opened")
  busy.value = true
  error.value = ""
  data.value = undefined
  model.value = undefined
  await load(true)
  try {
    const settings = await readSettings(user)
    model.value = settings.items.find(
      (p) =>
        p.id === (settings.bindings.translation || settings.main_profile_id),
    )
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
async function translate() {
  const current = epoch
  const p = model.value
  if (!p || busy.value) return
  const payload = {
    profile_id: p.id,
    output_limit: limit.value,
    revision: p.revision,
    first: first.value,
    last: last.value,
  }
  busy.value = true
  error.value = ""
  try {
    const confirmed = !!quote.value
    const q =
      quote.value ?? (await api.post<Quote>(path + "/preview", payload)).data
    if (!show.value || current !== epoch) return
    if (q.requires_confirmation && !confirmed) {
      quote.value = q
      return
    }
    quote.value = undefined
    const job = await withModel<{ id: string }>(user, p, path, {
      ...payload,
      preview_id: q.preview_id,
      confirmed,
    })
    submitted.value = { id: job.id, calls: q.calls }
    if (show.value && current === epoch) await load()
  } catch (e) {
    quote.value = undefined
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
async function cancel() {
  const job = running.value
  if (
    !job ||
    !window.confirm(
      "停止后续翻译？已发出的请求仍可能计费，已保存的译文会保留。",
    )
  )
    return
  busy.value = true
  try {
    await api.post("/jobs/" + job.id + "/cancel", { attempt: job.attempt })
    await load()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
async function download() {
  busy.value = true
  try {
    const blob = (
      await api.get<Blob>(path + "/pdf", {
        params: { first: first.value, last: last.value },
        responseType: "blob",
      })
    ).data
    error.value = ""
    const a = document.createElement("a")
    a.href = URL.createObjectURL(blob)
    a.download = (data.value?.title || "论文") + "-中文译文.pdf"
    a.click()
    window.setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  } catch {
    error.value = "下载失败，请刷新后再试。"
  } finally {
    busy.value = false
  }
}
function original(page: number) {
  show.value = false
  emit("jump", page)
}
</script>
<template>
  <button class="translate-entry" @click="open">
    <Languages :size="16" />{{ fromTask ? "查看译文" : "翻译" }}
  </button>
  <ElDialog
    v-model="show"
    append-to-body
    fullscreen
    destroy-on-close
    title="中文译文"
    class="translation-reader"
    @close="stop"
  >
    <section class="translation-wrap">
      <div class="bar">
        <strong>{{ data?.title || "正在读取论文…" }}</strong>
        <template v-if="data">
          <div class="tools">
            <fieldset :disabled="busy || !!quote || !!running">
              <select aria-label="翻译范围" v-model="mode" @change="choose">
                <option value="all">全文</option>
                <option value="custom">选择段落</option>
                <option
                  v-for="c in chapters"
                  :key="c.number"
                  :value="String(c.number)"
                >
                  {{ c.section }}
                </option>
              </select>
              <template v-if="mode === 'custom'">
                <select
                  aria-label="起始段落"
                  v-model.number="first"
                  @change="last = Math.max(first, last)"
                >
                  <option
                    v-for="r in data.items"
                    :key="r.number"
                    :value="r.number"
                  >
                    {{ r.number }} · {{ r.label }}
                  </option>
                </select>
                至
                <select aria-label="结束段落" v-model.number="last">
                  <option
                    v-for="r in data.items.slice(first - 1)"
                    :key="r.number"
                    :value="r.number"
                  >
                    {{ r.number }} · {{ r.label }}
                  </option>
                </select>
              </template>
            </fieldset>
            <span v-if="complete">{{
              mode === "all" ? "全文翻译完成" : "所选范围翻译完成"
            }}</span>
            <span v-else-if="!running && hasText">已译 {{ percent }}%</span>
            <button v-if="running" :disabled="busy" @click="cancel">
              停止翻译
            </button>
            <button
              v-if="complete"
              class="primary"
              :disabled="busy"
              @click="download"
            >
              <Download :size="16" />下载译文 PDF
            </button>
            <button
              v-else-if="!running && !quote"
              class="primary"
              :disabled="busy || !ready"
              @click="translate"
            >
              {{
                prior
                  ? "继续翻译"
                  : mode === "all"
                    ? "翻译全文"
                    : "翻译所选范围"
              }}
            </button>
          </div>
          <div v-if="hasText" class="pager">
            <button
              aria-label="译文上一页"
              :disabled="position <= 0"
              @click="go(pages[position - 1].page)"
            >
              ‹
            </button>
            <input
              aria-label="译文页码"
              inputmode="numeric"
              v-model="draft"
              @keydown.enter="go(Number(draft))"
              @change="go(Number(draft))"
            />
            <span>/ {{ pages.at(-1)?.page }}</span>
            <button
              aria-label="译文下一页"
              :disabled="position >= pages.length - 1"
              @click="go(pages[position + 1].page)"
            >
              ›
            </button>
            <button
              aria-label="缩小译文"
              :disabled="zoom <= 70"
              @click="resize(-10)"
            >
              −
            </button>
            <span>{{ zoom }}%</span>
            <button
              aria-label="放大译文"
              :disabled="zoom >= 180"
              @click="resize(10)"
            >
              +
            </button>
          </div>
          <span class="sr-only" aria-live="polite">
            <template v-if="complete"
              >翻译状态：{{
                mode === "all" ? "全文翻译完成" : "所选范围翻译完成"
              }}</template
            >
            <template v-else-if="!running && hasText"
              >翻译状态：已译 {{ percent }}%</template
            >
          </span>
          <p v-if="running" role="status">
            {{ runningLabel }}<template v-if="submitted?.id === running.id"
              >，预计调用 {{ submitted.calls }} 次</template
            >。关闭页面后仍会继续。
          </p>
          <template v-else-if="!complete">
            <p v-if="prior">
              {{
                prior.state === "cancelled"
                  ? "翻译已停止"
                  : prior.error_code === "STALE_PROFILE"
                    ? "模型设置已变更，请重新打开翻译页"
                    : ["INVALID_SEGMENTS", "OUTPUT_TRUNCATED"].includes(
                          prior.error_code || "",
                        )
                      ? "模型漏段、编号异常或输出截断，请确认后补译"
                      : prior.error_code === "MODEL_PARAMETERS"
                        ? "模型拒绝参数，请核对或降低输出上限"
                        : "翻译中断，请检查模型设置和用量"
              }}，已完成的段落会保留。
            </p>
            <p v-if="!ready">
              请先在模型设置中设置翻译模型或主模型并验证 API Key。
            </p>
            <p v-else-if="model">
              待译文字将发送至 {{ host(model.base_url) }} ·
              {{ model.model }}，按服务商规则计费。
            </p>
            <details v-if="!quote && ready" class="limits">
              <summary>全文优先 · 输出设置</summary>
              <label
                >模型输出上限
                <select v-model.number="limit" :disabled="busy">
                  <option
                    v-for="n in [4096, 8192, 16384, 32768, 65536]"
                    :key="n"
                    :value="n"
                  >
                    {{ n }} Token
                  </option>
                </select></label
              >
              <p>
                请按服务商限制设置，默认值为估算。超出预算时优先按章节拆分。
              </p>
            </details>
            <div v-if="quote" class="quote">
              <p>
                第 {{ first }}–{{ last }} 段 · 预计调用
                {{ quote.calls }} 次，输入 {{ quote.input_tokens }}、输出
                {{ quote.output_tokens }}，共约
                {{ quote.input_tokens + quote.output_tokens }}
                Token。实际用量以服务商为准。
              </p>
              <p v-if="quote.risk">
                上次中断的请求可能已计费，重试可能重复计费。
              </p>
              <button @click="quote = undefined">取消</button>
              <button class="primary" @click="translate">确认翻译</button>
            </div>
          </template>
        </template>
        <p v-if="error" role="alert">
          {{ error }} <button @click="open">重新加载</button>
        </p>
      </div>
      <div v-if="data && !hasText" class="empty">
        <Languages :size="34" />
        <h2>{{ running ? "正在生成中文译文…" : "尚无译文" }}</h2>
        <p>可翻译全文、章节或指定段落。完成后可阅读并下载纯译文 PDF。</p>
      </div>
      <div
        v-else-if="data"
        ref="scrollBox"
        class="sheets"
        role="region"
        aria-label="中文译文正文"
        tabindex="0"
        @scroll.passive="track"
        :style="{ fontSize: (17 * zoom) / 100 + 'px' }"
      >
        <article v-for="group in pages" :key="group.page">
          <header>
            <button v-if="!fromTask" @click="original(group.page)">
              原文第 {{ group.page }} 页 ↗
            </button>
            <span v-else>原文第 {{ group.page }} 页</span>
          </header>
          <div v-if="!group.items.length" class="gap">本页没有可译文字</div>
          <template v-for="r in group.items" :key="r.number">
            <OriginalFigure
              v-for="v in r.visuals?.filter((v) => !v.after)"
              :key="v.index"
              :path="path"
              :visual="v"
            />
            <div
              v-if="r.text"
              class="paragraph"
              :class="{ caption: r.visuals?.some((v) => !v.legacy) }"
            >
              <component :is="r.heading ? 'h2' : 'p'"
                ><TranslatedText :text="r.text"
              /></component>
            </div>
            <div v-else-if="r.number > 0" class="gap">
              第 {{ r.number }} 段待译
            </div>
            <OriginalFigure
              v-for="v in r.visuals?.filter((v) => v.after)"
              :key="v.index"
              :path="path"
              :visual="v"
            />
          </template>
        </article>
      </div>
    </section>
  </ElDialog>
</template>
<style scoped>
.translate-entry,
.bar button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 7px 12px;
  color: #126351;
  background: #e6f4ee;
  border-radius: 8px;
  white-space: nowrap;
  font-weight: 600;
}
.translation-wrap {
  color: #233d38;
  background: #f3f6f5;
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  min-width: 0;
}
:global(.el-dialog.translation-reader.is-fullscreen) {
  margin: 0;
  max-height: 100dvh;
  height: 100dvh;
  padding: 0;
  border-radius: 0;
  display: flex;
  flex-direction: column;
}
:global(.translation-reader .el-dialog__body) {
  display: flex;
  flex: 1;
  min-height: 0;
  min-width: 0;
}
:global(.translation-reader .el-dialog__header) {
  padding: 12px 48px 0 18px;
}
.sheets {
  overflow: auto;
  position: relative;
  padding: 16px;
  flex: 1;
  overscroll-behavior: contain;
}
.sheets:focus-visible {
  outline: 2px solid #167c71;
  outline-offset: -2px;
}
.pager,
.limits {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 13px;
}
.limits {
  display: block;
  margin-top: 6px;
}
.limits summary {
  color: #126351;
  cursor: pointer;
}
.pager input {
  width: 46px;
  text-align: center;
  border: 1px solid #cadbd5;
  border-radius: 6px;
  padding: 4px;
}
.pager button {
  padding: 3px 10px;
  font-size: 16px;
}
article header {
  font-size: 13px;
  color: #46786c;
  border-bottom: 1px solid #e1ebe7;
  margin-bottom: 18px;
  padding-bottom: 10px;
}
article header button:hover {
  text-decoration: underline;
}
.bar {
  max-height: 52dvh;
  overflow: auto;
}
article {
  min-height: 100%;
  box-shadow: 0 2px 8px #153a3210;
}
article:last-child {
  margin-bottom: 0;
}
.bar {
  position: sticky;
  top: 0;
  background: white;
  padding: 12px max(16px, calc(50% - 490px));
  border-bottom: 1px solid #dee8e4;
  z-index: 1;
}
.bar strong {
  display: block;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 17px;
}
.tools,
fieldset {
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
}
.tools {
  margin: 12px 0;
  color: #60736e;
  font-size: 13px;
}
fieldset {
  border: 0;
  padding: 0;
}
select {
  max-width: min(195px, 68vw);
  border: 1px solid #cadbd5;
  border-radius: 7px;
  padding: 7px;
  color: #183b32;
  background: white;
}
.bar .primary {
  background: #116c59;
  color: white;
}
.bar button:disabled {
  opacity: 0.5;
}
.bar p {
  font-size: 13px;
  line-height: 1.8;
}
.quote {
  background: #fff8eb;
  padding: 12px;
  color: #805413;
  border-radius: 8px;
}
.quote button {
  margin-top: 8px;
}
[role="alert"] {
  color: #a13529;
}
article {
  max-width: 820px;
  margin: 0 auto 20px;
  padding: clamp(18px, 5vw, 58px);
  background: white;
  border-radius: 10px;
}
.paragraph.caption {
  text-align: center;
  color: #45605b;
  font-size: 0.9em;
}
.paragraph {
  margin-bottom: 22px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  font-size: inherit;
  line-height: 1.9;
}
.gap {
  font: 13px sans-serif;
  color: #46786c;
}
.gap {
  padding: 6px 0;
}
h2 {
  font-size: 1.3em;
  font-weight: 600;
  line-height: 1.6;
}
.empty {
  text-align: center;
  padding: 50px 0;
  color: #54776e;
  line-height: 2;
}
.empty svg {
  margin: 0 auto 18px;
}
@media (max-width: 650px) {
  .bar {
    position: static;
  }
  select {
    max-width: 37vw;
  }
  .translate-entry {
    padding: 6px 8px;
  }
}
</style>
