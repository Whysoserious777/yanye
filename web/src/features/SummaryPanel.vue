<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue"
import { ElDialog } from "element-plus"
import { LoaderCircle, NotebookPen } from "lucide-vue-next"
import { api, errorCode, errorText, useLibrary } from "../app/data"
import { hasKey, readSettings, withModel, type Profile } from "../app/models"
import CitedText from "./CitedText.vue"
import EvidenceList from "./EvidenceList.vue"
import { evidenceFor, type Evidence } from "./reading"

const props = defineProps<{ version: string }>()
const emit = defineEmits<{
  jump: [page: number, box: number[] | null]
  parse: []
}>()
const user = useLibrary().user!.id
const path = "/versions/" + props.version + "/summary"

type Op = {
  id: string
  state: string
  error?: string | null
  error_code?: string | null
  language?: string | null
  created_at?: string
  parse?: { state: string } | null
  result?: { summary: string; language: string; evidence: Evidence[] } | null
}
type Summary = {
  id?: string
  created_at?: string
  summary: string
  language: string
  evidence: Evidence[]
}
type State = { summary: Summary | null; active: Op | null; latest?: Op | null }

const show = ref(false),
  loading = ref(false),
  busy = ref(false),
  error = ref("")
const data = ref<State>(),
  activeOp = ref<Op | null>(null),
  model = ref<Profile>()
const modelLoaded = ref(false)
const language = ref<"zh" | "en">("zh")
const consent = ref(false),
  remember = ref(false)
let timer = 0,
  epoch = 0,
  failures = 0,
  resumeId = ""
const readyModel = computed(() => !!model.value && hasKey(user, model.value))
const refs = computed(
  () => data.value?.summary?.evidence.map((item) => item.ref) || [],
)
const progressText = computed(() => {
  const op = activeOp.value
  if (!op) return ""
  if (op.state === "waiting_parse") {
    const state = op.parse?.state
    return ["polling", "uploading"].includes(state || "")
      ? "MinerU 正在解析论文，完成后自动生成总结…"
      : "正在准备解析论文…"
  }
  if (op.state === "ready") return "论文解析完成，正在准备生成总结…"
  if (op.state === "running") return "正在生成总结…"
  return ""
})
function stop() {
  epoch++
  window.clearTimeout(timer)
  failures = 0
  resumeId = ""
}
function later(fn: () => void, delay: number) {
  window.clearTimeout(timer)
  timer = window.setTimeout(fn, delay)
}
function backoff() {
  failures = Math.min(failures + 1, 3)
  return 2500 * 2 ** (failures - 1)
}
function time(value?: string) {
  return value ? new Date(value).toLocaleString("zh-CN") : ""
}
async function loadModel() {
  try {
    const settings = await readSettings(user)
    model.value = settings.items.find(
      (item) =>
        item.id === (settings.bindings.reader || settings.main_profile_id),
    )
  } catch (e) {
    error.value = errorText(e)
  } finally {
    modelLoaded.value = true
  }
}
function open() {
  show.value = true
  modelLoaded.value = false
  void load()
  void loadModel()
}
async function load() {
  stop()
  loading.value = true
  error.value = ""
  try {
    const result = (await api.get<State>(path)).data
    data.value = result
    activeOp.value = result.active
    const lang = result.active?.language ?? result.summary?.language
    if (lang === "en" || lang === "zh") language.value = lang
    if (result.active) later(poll, 600)
  } catch (e) {
    error.value = errorText(e)
  } finally {
    loading.value = false
  }
}
async function poll() {
  const current = activeOp.value
  if (!current || !show.value) return
  const at = epoch
  try {
    const { data: op } = await api.get<Op>("/operations/" + current.id)
    if (at !== epoch) return
    failures = 0
    error.value = ""
    if (op.state === "succeeded") {
      activeOp.value = null
      error.value = ""
      if (op.result)
        data.value = {
          summary: { ...op.result, id: op.id, created_at: op.created_at },
          active: null,
          latest: op,
        }
      return
    }
    if (op.state === "failed" || op.state === "cancelled") {
      activeOp.value = null
      if (op.state === "failed")
        error.value = op.error || "生成失败，请稍后重试。"
      else error.value = ""
      return
    }
    activeOp.value = op
    // 服务重启后原线程丢失；对同一操作重新授权一次即可继续，不会重复计费。
    if (op.state === "ready" && model.value && resumeId !== op.id) {
      resumeId = op.id
      try {
        await withModel<Op>(
          user,
          model.value,
          "/operations/" + op.id + "/authorize-models",
          { profile_id: model.value.id, revision: model.value.revision },
        )
      } catch (e) {
        resumeId = ""
        error.value = errorText(e)
      }
    }
    later(poll, 1200)
  } catch (e) {
    if (at !== epoch) return
    error.value = errorText(e)
    if (show.value) later(poll, backoff())
  }
}
async function requestSummary(extra: Record<string, unknown>) {
  const profile = model.value
  if (!profile || busy.value) return
  if (!hasKey(user, profile)) {
    error.value = "请先在模型设置中为阅读模型填写 API Key"
    return
  }
  busy.value = true
  error.value = ""
  let options = { ...extra }
  try {
    for (;;) {
      try {
        const result = await withModel<{
          operation_id: string
          state: string
        }>(user, profile, path, {
          profile_id: profile.id,
          revision: profile.revision,
          language: language.value,
          ...options,
        })
        stop()
        activeOp.value = {
          id: result.operation_id,
          state: result.state,
          language: language.value,
          parse: null,
        }
        if (result.state === "waiting_parse") emit("parse")
        later(poll, 300)
        break
      } catch (e) {
        const code = errorCode(e)
        if (code === "CONFIRM_RISK" && !options.confirm_risk) {
          if (!window.confirm(errorText(e))) {
            error.value = errorText(e)
            break
          }
          // 结果未知的付费调用必须由用户明确确认后再重试，仍在同一请求名额内。
          options = { ...options, confirm_risk: true }
          continue
        }
        if (code === "CONFIRMATION_REQUIRED" && !options.approve_parse) {
          consent.value = true
          break
        }
        error.value = errorText(e)
        break
      }
    }
  } finally {
    busy.value = false
  }
}
function generate() {
  void requestSummary({})
}
function approve() {
  consent.value = false
  void requestSummary({
    approve_parse: true,
    remember_parse: remember.value,
  })
}
async function cancel() {
  const op = activeOp.value
  if (!op) return
  if (
    !window.confirm(
      "停止生成总结？已发出的模型请求仍可能计费，已完成的总结会保留。",
    )
  )
    return
  busy.value = true
  try {
    await api.post("/operations/" + op.id + "/cancel", {})
    stop()
    activeOp.value = null
    error.value = ""
    await load()
  } catch (e) {
    error.value = errorText(e)
  } finally {
    busy.value = false
  }
}
function jumpEvent(evidence: Evidence) {
  if (!evidence.page_no) {
    error.value = "该证据缺少页码定位，请直接在原文中查找。"
    return
  }
  show.value = false
  emit("jump", evidence.page_no, evidence.bbox)
}
function cite(ref: number) {
  const evidence = evidenceFor(data.value?.summary?.evidence || [], ref)
  if (evidence) jumpEvent(evidence)
}
function jump(page: number, box: number[] | null) {
  show.value = false
  emit("jump", page, box)
}
onBeforeUnmount(stop)
</script>
<template>
  <button class="reading-entry" @click="open">
    <NotebookPen :size="16" />总结
  </button>
  <ElDialog
    v-model="show"
    append-to-body
    title="单篇总结"
    width="min(640px,94vw)"
    class="summary-panel"
    @close="stop"
  >
    <section class="panel">
      <p v-if="loading" role="status">正在读取总结…</p>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <div v-if="activeOp" class="progress" role="status">
        <LoaderCircle v-if="progressText" class="spin" :size="16" />
        <span>{{ progressText }}</span>
        <button class="outline-btn" :disabled="busy" @click="cancel">
          取消
        </button>
      </div>
      <p v-if="model" class="model">
        阅读模型：{{ model.name
        }}<span v-if="!hasKey(user, model)"
          >（未填写 API Key，请先在模型设置中配置）</span
        >
      </p>
      <p v-else-if="modelLoaded && !error" class="model">
        尚未配置阅读模型，请先在模型设置中选择主模型或阅读角色模型。
      </p>
      <div v-if="!activeOp" class="actions">
        <label
          >总结语言
          <select v-model="language" :disabled="busy">
            <option value="zh">中文</option>
            <option value="en">English</option>
          </select>
        </label>
        <button
          class="primary"
          :disabled="busy || !readyModel"
          @click="generate"
        >
          {{
            busy ? "正在提交…" : data?.summary ? "重新生成" : "生成总结"
          }}
        </button>
      </div>
      <p v-if="!activeOp" class="hint">
        单篇总结直接执行，不进入任务中心。若论文尚未解析，会先请求
        MinerU 解析授权，解析完成后自动继续原总结。
      </p>
      <p
        v-if="data?.latest?.state === 'failed' && data.latest.error && !activeOp"
        class="warn"
        role="status"
      >
        上次生成未完成：{{ data.latest.error }}
      </p>
      <article
        v-if="data?.summary"
        class="result"
        aria-label="总结结果"
      >
        <div class="meta">
          最近一次成功总结 · {{ time(data.summary.created_at) }} ·
          {{ data.summary.language === "en" ? "English" : "中文" }}
        </div>
        <p class="answer">
          <CitedText
            :text="data.summary.summary"
            :refs="refs"
            @cite="cite"
          />
        </p>
        <h4 v-if="data.summary.evidence.length">原文证据</h4>
        <EvidenceList
          :evidence="data.summary.evidence"
          @jump="jump"
        />
        <p v-if="!data.summary.evidence.length" class="hint">
          本次总结未提供原文证据，请核对内容。
        </p>
      </article>
      <p v-else-if="!loading && !activeOp" class="hint">
        还没有总结。生成后会在这里显示结论、原文证据与回跳入口。
      </p>
    </section>
    <template #footer>
      <div class="footer">
        <button @click="show = false">关闭</button>
      </div>
    </template>
  </ElDialog>
  <ElDialog
    v-model="consent"
    append-to-body
    title="确认解析论文"
    width="min(420px,92vw)"
  >
    <p class="consent-text">
      生成总结前需要先将该版本的完整 PDF 发送给
      MinerU 在线解析（使用平台额度）。拒绝后不会上传，仍可阅读原文。
    </p>
    <label class="remember"
      ><input v-model="remember" type="checkbox" />
      记住对今后论文解析的授权</label
    >
    <template #footer>
      <div class="footer">
        <button @click="consent = false">暂不解析</button>
        <button class="primary" :disabled="busy" @click="approve">
          同意并解析
        </button>
      </div>
    </template>
  </ElDialog>
</template>
<style scoped>
.panel {
  display: grid;
  gap: 12px;
  min-width: 0;
}
.reading-entry {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex: none;
  height: 34px;
  padding: 0 12px;
  border: 1px solid #d8dfde;
  border-radius: 8px;
  background: white;
  color: #34484d;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
}
.reading-entry:hover {
  color: var(--pine);
  border-color: var(--pine);
}
.actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.actions label {
  display: flex;
  align-items: center;
  gap: 8px;
}
.actions select {
  height: 36px;
  padding: 0 8px;
  border: 1px solid #d5dfdc;
  border-radius: 8px;
  background: white;
}
.model,
.hint,
.meta,
.page {
  color: var(--muted);
  font-size: 12px;
  line-height: 1.7;
  overflow-wrap: anywhere;
}
.model span {
  color: #a15a1d;
}
.progress {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #eff7f5;
  color: #0e6658;
  font-size: 13px;
}
.progress .outline-btn {
  margin-left: auto;
  min-height: 32px;
  padding: 0 10px;
  font-size: 12px;
}
.result {
  display: grid;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--line);
}
.answer {
  line-height: 1.85;
  overflow-wrap: anywhere;
}
.result h4 {
  font-size: 13px;
  font-weight: 600;
  color: #33484e;
  margin-top: 6px;
}
.warn {
  padding: 9px 12px;
  border-radius: 8px;
  background: #fff4e2;
  color: #86541a;
  font-size: 13px;
  line-height: 1.65;
}
.footer {
  display: flex;
  justify-content: flex-end;
  gap: 10px;
}
.footer button:not(.primary) {
  min-height: 36px;
  padding: 0 12px;
}
.consent-text {
  line-height: 1.75;
}
.remember {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-top: 14px;
}
@media (prefers-reduced-motion: no-preference) {
  .spin {
    animation: turn 1s linear infinite;
  }
}
@keyframes turn {
  to {
    transform: rotate(360deg);
  }
}
</style>
