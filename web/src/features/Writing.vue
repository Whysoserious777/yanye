<script setup lang="ts">
import LiteratureMap from "./LiteratureMap.vue"
import WritingBody from "./WritingBody.vue"
import PlanSearch from "./PlanSearch.vue"
import {
  modeName,
  planLabels,
  type Mode,
  type Plan,
  type Proposal,
} from "./researchPlan"
import WritingChat from "./WritingChat.vue"
import { nextTick, computed, onMounted, onBeforeUnmount, ref } from "vue"
import { readSettings, withModel } from "../app/models"
import { ElMessage, ElMessageBox } from "element-plus"
import {
  ArrowLeft,
  FileText,
  FolderOpen,
  Plus,
  Upload,
  Download,
} from "lucide-vue-next"
import {
  api,
  errorText,
  useLibrary,
  type Project,
  type Paper,
} from "../app/data"

const props = defineProps<{ project: Project; papers: Paper[] }>()
const emit = defineEmits<{
  open: [source: { paper: Paper; version: string; initialPage?: number }]
}>()
function locate(version: string, page: number | null) {
  const paper = props.papers.find((p) => p.current_version_id === version)
  if (!paper) return ElMessage.warning("论文已变更或不在当前课题中")
  opened.value = false
  emit("open", { paper, version, initialPage: page ?? undefined })
}
const db = useLibrary()
type Chapter = { title: string; focus: string }
type Outline = {
  chapters: Chapter[]
  confirmed: boolean
  stale: boolean
  title_direction?: string
}
type Result = {
  id: string
  label: string
  text: string
  role: "direction" | "comparison"
}
const results = ref<Result[]>([])
const directions = computed(() =>
  results.value.filter((r) => r.role === "direction"),
)
const comparisons = computed(() =>
  results.value.filter((r) => r.role === "comparison"),
)
const selectedDirections = computed(() =>
  directions.value.filter((r) => draft.value.research.includes(r.id)),
)
const supporting = computed(() =>
  comparisons.value.filter((r) => draft.value.research.includes(r.id)),
)
const missing = computed(() =>
  draft.value.research.filter((id) => !results.value.some((r) => r.id === id)),
)
const custom = ref(false)
const typed = ref("")
const assistant = ref<InstanceType<typeof WritingChat>>()
const opened = ref(false)
const writingLocked = ref(false),
  bodyEditing = ref(false)
async function syncDraft(id: string) {
  try {
    const { data } = await api.get("/manuscripts/" + id)
    if (
      draft.value.id !== id ||
      settingsDirty.value ||
      outlineDirty.value ||
      data.lock_version < (draft.value.lock_version ?? 0)
    )
      return
    drafts.value = drafts.value.map((r) => (r.id === id ? data : r))
    edit(data)
  } catch (e) {
    ElMessage.error(errorText(e))
  }
}
const direction = computed({
  get: () =>
    custom.value
      ? "custom"
      : selectedDirections.value.length > 1
        ? undefined
        : (selectedDirections.value[0]?.id ?? ""),
  set: (id: string) => {
    draft.value.research = draft.value.research.filter(
      (k) => !directions.value.some((r) => r.id === k),
    )
    if (custom.value) typed.value = draft.value.custom_direction
    custom.value = id === "custom"
    draft.value.custom_direction = custom.value ? typed.value : ""
    if (id && !custom.value) draft.value.research.push(id)
  },
})
const chapters = ref<Chapter[]>([])
const savedSettings = ref("")
const savedOutline = ref<Outline>()
const settingsDirty = computed(
  () =>
    (custom.value && !draft.value.custom_direction.trim()) ||
    JSON.stringify(draft.value) !== savedSettings.value,
)
const outlineDirty = computed(
  () =>
    JSON.stringify(chapters.value) !==
    JSON.stringify(savedOutline.value?.chapters ?? []),
)
const valid = computed(
  () =>
    chapters.value.length >= 2 &&
    chapters.value.every((c) => c.title.trim() && c.focus.trim()),
)
const generating = ref(false)
type Draft = {
  research_plans: Record<Mode, Plan>
  custom_direction: string
  requirements: string
  research: string[]
  outline?: Outline
  id?: string
  title: string
  kind: Mode | ""
  language: string
  citation_style: string
  lock_version?: number
  materials: string[]
  papers: string[]
}
type Mapping = {
  sheet: string
  column: number
  header: number
  metric: string
  unit: string
}
type Item = {
  id: string
  group_id: string
  revision: number
  name: string
  kind: string
  ready: boolean
  pending: boolean
  has_file: boolean
}
const materialRoles = {
  note: "研究笔记",
  idea: "个人观点",
  experiment: "实验记录",
}
const materialRole = ref<keyof typeof materialRoles>("note")
type Detail = Item & {
  content: {
    role?: keyof typeof materialRoles
    text?: string
    caption?: string
    warning?: string
    segments?: {
      page?: number
      paragraph?: number
      table?: number
      row?: number
      text: string
    }[]
    sheets?: Record<string, (string | null)[][]>
    mapping?: Mapping
  }
}
const path = "/projects/" + props.project.id
const fresh = (): Draft => ({
  custom_direction: "",
  requirements: "",
  research: [],
  title: "",
  kind: "",
  research_plans: { empirical: {}, review: {} },
  language: "zh",
  citation_style: "gbt7714",
  materials: [],
  papers: [],
})
const mapping = (): Mapping => ({
  sheet: "",
  column: 1,
  header: 1,
  metric: "",
  unit: "",
})
const tab = ref<"draft" | "material">("draft"),
  busy = ref(false),
  failed = ref(false)
const drafts = ref<Draft[]>([]),
  materials = ref<Item[]>([]),
  draft = ref(fresh()),
  detail = ref<Detail>()
const name = ref(""),
  text = ref(""),
  caption = ref(""),
  map = ref(mapping()),
  image = ref(""),
  fileInput = ref<HTMLInputElement>()
const offset = ref(0),
  adding = ref(false)
const latest = computed(() =>
  materials.value.filter(
    (m) =>
      !materials.value.some(
        (n) => m.group_id === n.group_id && n.revision > m.revision,
      ),
  ),
)
const rows = computed(
  () => detail.value?.content.sheets?.[map.value.sheet] ?? [],
)
const headers = computed(() => rows.value[map.value.header - 1] ?? [])
const current = computed(() =>
  latest.value.some((m) => m.id === detail.value?.id),
)
const size = computed(
  () => rows.value.length || detail.value?.content.segments?.length || 0,
)
const labels: Record<string, string> = {
  table: "数据表",
  document: "文档",
  text: "文字",
  image: "图片",
  scan: "扫描件",
  failed: "未读取",
}
let closed = false
onBeforeUnmount(() => {
  remember()
  window.removeEventListener("pagehide", remember)
  closed = true
  URL.revokeObjectURL(image.value)
})
function series(id: string) {
  return materials.value.filter((m) => m.group_id === id && m.ready)
}
function pick(group: string, id: string) {
  const ids = series(group).map((m) => m.id)
  draft.value.materials = draft.value.materials.filter((x) => !ids.includes(x))
  if (id) draft.value.materials.push(id)
}
async function run(action: () => Promise<void>) {
  if (busy.value) return
  busy.value = true
  try {
    await action()
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(errorText(e))
  } finally {
    busy.value = false
  }
}
async function load() {
  failed.value = true
  const [a, b, c] = await Promise.all([
    api.get(path + "/manuscripts"),
    api.get(path + "/materials"),
    api.get(path + "/writing-results"),
  ])
  results.value = c.data
  drafts.value = a.data
  materials.value = b.data
  failed.value = false
}
const hasBody = ref(false)
const step = ref(1)
const steps = ["写作设置", "设计大纲", "撰写正文"]
const stepBar = ref<HTMLElement>()
const cacheKey = "writing:" + db.user?.id + ":" + props.project.id
let initialized = false
const setupIssue = computed(() => {
  if (!draft.value.title.trim() || !draft.value.kind)
    return "请填写标题并选择写作模式"
  if (draft.value.kind === "review" && !draft.value.papers.length)
    return "文献综述至少需要一篇参考论文"
  if (missing.value.length || selectedDirections.value.length > 1)
    return "请核对所选研究成果"
  if (custom.value && !draft.value.custom_direction.trim())
    return "请填写自定义方向"
  return ""
})
const outlineReady = computed(
  () => !!draft.value.id && !settingsDirty.value && !setupIssue.value,
)
const directionReady = computed(
  () =>
    !!direction.value ||
    !!currentPlan.value.contribution?.trim() ||
    savedOutline.value?.title_direction === draft.value.title,
)
const bodyReady = computed(
  () =>
    outlineReady.value &&
    directionReady.value &&
    !outlineDirty.value &&
    !!savedOutline.value?.confirmed &&
    !savedOutline.value.stale,
)
function allowed(n: number) {
  if (n === 1) return !outlineDirty.value
  if (n === 2) return outlineReady.value
  return (
    bodyReady.value ||
    (hasBody.value && !settingsDirty.value && !outlineDirty.value)
  )
}
function go(n: number) {
  if (!allowed(n) || bodyEditing.value) return
  step.value = n
  nextTick(() => stepBar.value?.scrollIntoView({ block: "start" }))
}
function remember() {
  if (!initialized || closed) return
  try {
    sessionStorage.setItem(
      cacheKey,
      JSON.stringify({
        id: draft.value.id,
        version: draft.value.lock_version,
        step: step.value,
        changes: settingsDirty.value ? draft.value : null,
        outline: outlineDirty.value ? chapters.value : null,
        custom: custom.value,
        typed: typed.value,
      }),
    )
  } catch {
    ElMessage.warning("浏览器未能保留本次未保存的设置")
  }
}
function resume() {
  const target = new URLSearchParams(window.location.search).get("draft")
  let state
  try {
    state = JSON.parse(sessionStorage.getItem(cacheKey) || "null")
  } catch {
    state = null
  }
  const id = target || state?.id
  const row =
    drafts.value.find((r) => r.id === id) ??
    (state && !id ? undefined : drafts.value[0])
  edit(row)
  step.value = target && bodyReady.value ? 3 : 1
  if (state && state.id === row?.id && !target) {
    if (state.version === row?.lock_version) {
      if (state.changes) Object.assign(draft.value, state.changes)
      if (state.outline) chapters.value = state.outline
      custom.value = state.custom
      typed.value = state.typed
    } else if (state.changes || state.outline) {
      ElMessage.warning("文稿版本已变化，已读取最新保存的内容")
    }
    if ([1, 2, 3].includes(state.step) && allowed(state.step))
      step.value = state.step
  }
  initialized = true
}
const currentPlan = computed(() =>
  draft.value.kind ? draft.value.research_plans[draft.value.kind] : {},
)
const filled = computed(
  () => Object.values(currentPlan.value).filter((v) => v?.trim()).length,
)
function edit(row: Draft = fresh()) {
  if (draft.value.id !== row.id) hasBody.value = false
  savedOutline.value = row.outline
  chapters.value = row.outline?.chapters.map((c) => ({ ...c })) ?? []
  custom.value = !!row.custom_direction
  typed.value = row.custom_direction || ""
  draft.value = {
    custom_direction: typed.value,
    requirements: row.requirements || "",
    research: [...row.research],
    id: row.id,
    lock_version: row.lock_version,
    title: row.title,
    kind: row.kind,
    research_plans: {
      empirical: { ...row.research_plans?.empirical },
      review: { ...row.research_plans?.review },
    },
    language: row.language,
    citation_style: row.citation_style,
    papers: [...row.papers],
    materials: [...row.materials],
  }
  savedSettings.value = JSON.stringify(draft.value)
}
function copyDirection(text: string) {
  direction.value = "custom"
  draft.value.custom_direction = text
}
function switchDraft(row?: Draft) {
  if (
    (!bodyEditing.value && !outlineDirty.value && !settingsDirty.value) ||
    window.confirm("当前修改尚未保存，切换文稿会放弃本次编辑。继续切换？")
  ) {
    edit(row)
    step.value = 1
  }
}
function move(i: number, to: number) {
  const list = chapters.value
  ;[list[i], list[to]] = [list[to], list[i]]
}
function removeChapter(i: number) {
  if (window.confirm("移除这一章？保存大纲后生效。"))
    chapters.value.splice(i, 1)
}
function updateOutline(action: "generate" | "save" | "confirm") {
  return run(async () => {
    const d = draft.value
    if (!d.id || settingsDirty.value || !db.user) return
    const url = "/manuscripts/" + d.id + "/outline"
    const config = { headers: { "If-Match": String(d.lock_version) } }
    let row: Draft
    if (action === "generate") {
      const { data: p } = await api.post(url + "/preview", {}, config)
      const user = db.user.id
      const profile = (await readSettings(user)).items.find(
        (x) => x.id === p.profile_id && x.revision === p.revision,
      )
      if (!profile) throw new Error("模型配置已变化，请刷新")
      await ElMessageBox.confirm(
        profile.model +
          " 将按" +
          modeName[d.kind as Mode] +
          "写作，接收当前研究方案、文稿标题、" +
          d.papers.length +
          " 篇论文的题录与摘要节选、" +
          d.materials.length +
          " 份材料节选及 " +
          supporting.value.length +
          " 项对比结论。研究方向为「" +
          (d.custom_direction ||
            selectedDirections.value[0]?.label ||
            d.title) +
          "」。预计调用 1 次，输入约 " +
          p.input_tokens +
          " tokens，最多输出 " +
          p.output_tokens +
          " tokens。" +
          (chapters.value.length ? "成功后将替换当前大纲及未保存的编辑。" : ""),
        "确认生成大纲",
        { confirmButtonText: "发送并生成", cancelButtonText: "取消" },
      )
      generating.value = true
      try {
        row = await withModel<Draft>(
          user,
          profile,
          url,
          { preview_id: p.preview_id, confirmed: true },
          200000,
          d.lock_version,
        )
      } finally {
        generating.value = false
      }
    } else if (action === "save") {
      row = (await api.put(url, { chapters: chapters.value }, config)).data
    } else {
      row = (
        await api.post(
          url + "/confirm",
          {},
          { ...config, params: { use_title: !direction.value } },
        )
      ).data
    }
    drafts.value = drafts.value.map((r) => (r.id === row.id ? row : r))
    edit(row)
    ElMessage.success(
      action === "confirm"
        ? "大纲已确认，尚未生成正文"
        : "大纲已保存，请核对后确认",
    )
  })
}
function start() {
  return run(async () => {
    await load()
    resume()
  })
}
onMounted(() => {
  window.addEventListener("pagehide", remember)
  start()
})
async function discuss(mode: string) {
  if (writingLocked.value || bodyEditing.value)
    return ElMessage.warning("请先完成本章编辑或暂停生成")
  opened.value = true
  tab.value = "draft"
  await nextTick()
  if (mode === "plan")
    assistant.value?.suggest(
      "direction",
      "请基于已保存的方向和方案，核对最接近的已有工作、研究空白和反例，按当前写作模式补全七项方案，标出尚需验证的部分。",
    )
  else assistant.value?.choose(mode)
}
function adopt(field: string, value: string | Chapter[] | Proposal) {
  if (busy.value || settingsDirty.value || outlineDirty.value) return
  if (field === "plan") {
    if (hasBody.value || !draft.value.kind)
      return ElMessage.warning("已有正文，请新建文稿采用新方案")
    const suggestion = value as Proposal
    if (suggestion.direction) copyDirection(suggestion.direction)
    for (const [key, text] of Object.entries(suggestion.plan)) {
      if (text?.trim()) currentPlan.value[key as keyof Plan] = text
    }
  } else if (field === "outline")
    chapters.value = (value as Chapter[]).map((c) => ({ ...c }))
  else if (field === "direction") {
    direction.value = "custom"
    draft.value.custom_direction = String(value)
  } else if (field === "requirements") draft.value.requirements = String(value)
  else if (field === "title") draft.value.title = String(value)
  opened.value = false
  step.value = field === "outline" ? 2 : 1
  nextTick(() =>
    document
      .querySelector(
        field === "outline"
          ? ".chapter"
          : field === "plan"
            ? ".research-plan"
            : field === "direction"
              ? ".direction"
              : field === "requirements"
                ? ".requirements"
                : ".settings input",
      )
      ?.scrollIntoView({ block: "center" }),
  )
  ElMessage.success("建议已填入，请核对后保存")
}
async function advance() {
  if (setupIssue.value) return
  if (!outlineReady.value) await save()
  if (outlineReady.value) go(2)
}
// 正文页异步上报 hasBody，保存前先向服务端确认，避免把已归档论文误当作失效论文剔除
async function bodyExists(id: string | undefined) {
  if (!id) return false
  const { data } = await api.get<{ blocks: unknown[] }>(
    "/manuscripts/" + id + "/writing",
  )
  return data.blocks.length > 0
}
async function save() {
  if (!draft.value.kind) return ElMessage.warning("请先选择写作模式")
  if (writingLocked.value || bodyEditing.value) return
  if (custom.value && !draft.value.custom_direction.trim())
    return ElMessage.warning("请填写自定义方向")
  if (outlineDirty.value) return
  await run(async () => {
    const { id, lock_version, ...data } = draft.value
    if (!hasBody.value && (await bodyExists(id))) hasBody.value = true
    if (!hasBody.value) data.papers = data.papers.filter((id) =>
      props.papers.some((p) => p.id === id),
    )
    const response = id
      ? await api.patch("/manuscripts/" + id, data, {
          headers: { "If-Match": String(lock_version) },
        })
      : await api.post(path + "/manuscripts", data)
    edit(response.data)
    await load()
    ElMessage.success("文稿设置已保存")
  })
}
function inspectMaterial(id: string) {
  tab.value = "material"
  return open(id)
}
function addText() {
  reset()
  adding.value = true
}
function changeSheet() {
  map.value = { ...mapping(), sheet: map.value.sheet }
  offset.value = 0
}
function reset() {
  detail.value = undefined
  materialRole.value = "note"
  text.value = ""
  caption.value = ""
  name.value = ""
  offset.value = 0
  URL.revokeObjectURL(image.value)
  image.value = ""
}
async function show(row: Detail) {
  reset()
  adding.value = false
  detail.value = row
  materialRole.value = row.content.role ?? "note"
  text.value = row.content.text ?? ""
  caption.value = row.content.caption ?? ""
  map.value = {
    ...mapping(),
    sheet: Object.keys(row.content.sheets ?? {})[0] ?? "",
    ...row.content.mapping,
  }
  if (row.kind === "image") {
    const res = await api.get("/materials/" + row.id + "/file", {
      responseType: "blob",
    })
    if (!closed) image.value = URL.createObjectURL(res.data)
  }
}
function open(id: string) {
  return run(async () => show((await api.get("/materials/" + id)).data))
}
function download() {
  return run(async () => {
    const row = detail.value!
    const res = await api.get("/materials/" + row.id + "/file", {
      responseType: "blob",
    })
    const a = document.createElement("a")
    a.href = URL.createObjectURL(res.data)
    a.download = row.name
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 30000)
  })
}
function create(file?: File) {
  return run(async () => {
    const body = new FormData()
    if (file) body.set("file", file)
    else {
      body.set("role", materialRole.value)
      body.set("name", name.value)
      body.set("text", text.value)
    }
    const { data } = await api.post(path + "/materials", body)
    if (db.user) db.user.used_bytes = data.used_bytes
    await load()
    await show(data)
  })
}
function upload() {
  const input = fileInput.value!
  const file = input.files?.[0]
  input.value = ""
  if (file) void create(file)
}
function update() {
  return run(async () => {
    const row = detail.value!
    const { data } = await api.patch("/materials/" + row.id, {
      revision: row.revision,
      role: materialRole.value,
      text: text.value,
      caption: caption.value,
      ...(row.kind === "table" ? map.value : {}),
    })
    await load()
    await show(data)
    ElMessage.success("已保存新版本，原文稿仍使用此前选定的版本")
  })
}
function scan() {
  return run(async () => {
    const row = detail.value!,
      base = "/materials/" + row.id
    if (!row.pending) {
      await ElMessageBox.confirm(
        "将《" +
          row.name +
          "》第 " +
          row.revision +
          " 版完整 PDF 发送给 MinerU，仅用于本次文字解析。授权只对这一版生效，不包含模型使用授权。取消后仍可手动补录。",
        "确认发送扫描件",
        { confirmButtonText: "仅发送这一次", cancelButtonText: "留在本地" },
      )
      const permit = await api.post(base + "/approval", {
        revision: row.revision,
        consent: true,
      })
      try {
        await api.post(base + "/parse", { mode: "mineru", ...permit.data })
      } finally {
        await show((await api.get(base)).data)
      }
    } else {
      const res = await api.post(base + "/poll")
      await load()
      await show(res.data)
      if (res.data.pending) ElMessage.info("解析尚未完成，请稍后查询")
    }
  })
}
function column(n: number): string {
  return n > 26
    ? column(Math.floor((n - 1) / 26)) + column(((n - 1) % 26) + 1)
    : String.fromCharCode(64 + n)
}
</script>

<template>
  <main class="writing" :class="{ split: opened && tab === 'draft' }">
    <div class="work" :inert="opened && tab === 'draft'">
      <router-link class="back" :to="path"><ArrowLeft />课题论文</router-link>
      <div class="writing-head">
        <h1>论文写作</h1>
        <button
          v-if="!opened || tab !== 'draft'"
          class="accent"
          :disabled="writingLocked || bodyEditing"
          @click="discuss('auto')"
        >
          AI 写作助手
        </button>
      </div>
      <nav>
        <button :aria-pressed="tab === 'draft'" @click="tab = 'draft'">
          <FileText />文稿 {{ drafts.length }}</button
        ><button
          :disabled="bodyEditing"
          :aria-pressed="tab === 'material'"
          @click="tab = 'material'"
        >
          <FolderOpen />研究材料 {{ latest.length }}
        </button>
      </nav>
      <p v-if="failed">
        {{ busy ? "正在读取课题…" : "课题加载失败" }}
        <button v-if="!busy" @click="start">重新加载</button>
      </p>
      <fieldset v-else :disabled="busy" :aria-busy="busy">
        <template v-if="tab === 'draft'">
          <div class="list">
            <button class="accent" @click="switchDraft()">
              <Plus />新建文稿
            </button>
            <button
              v-for="d in drafts"
              :key="d.id"
              class="entry"
              :aria-pressed="draft.id === d.id"
              @click="switchDraft(d)"
            >
              {{ d.title
              }}<small
                >{{ d.kind ? modeName[d.kind] : "待选择" }} ·
                {{ d.language === "zh" ? "中文" : "英文" }}</small
              >
            </button>
          </div>
          <form @submit.prevent="step === 1 && save()">
            <div class="steps" ref="stepBar" role="group" aria-label="写作步骤">
              <button
                v-for="(label, i) in steps"
                type="button"
                :key="label"
                :aria-current="step === i + 1 ? 'step' : undefined"
                :disabled="bodyEditing || !allowed(i + 1)"
                @click="go(i + 1)"
              >
                <span>{{ i + 1 }}</span>{{ label }}
              </button>
            </div>
            <small v-if="step > 1"
              >{{ draft.title }} ·
              {{ draft.kind && modeName[draft.kind] }}</small
            >
            <div
              :inert="writingLocked || bodyEditing"
              style="display: contents"
            >
              <div v-if="step === 1" class="settings" :inert="outlineDirty">
                <h2>{{ draft.id ? "文稿设置" : "新建文稿" }}</h2>
                <label
                  >文稿标题<input
                    required
                    v-model.trim="draft.title"
                    maxlength="200"
                    placeholder="输入这篇文稿的标题"
                /></label>
                <fieldset class="modes" :disabled="hasBody">
                  <legend>写作模式 · 必选</legend>
                  <div class="mode-options">
                    <label v-for="(label, key) in modeName" :key="key">
                      <input
                        type="radio"
                        required
                        name="writing-mode"
                        v-model="draft.kind"
                        :value="key"
                      />
                      <span
                        ><strong>{{ label }}</strong
                        ><small>{{
                          key === "empirical"
                            ? "提出方法或假设，用实验检验"
                            : "归纳已有研究，比较证据与分歧"
                        }}</small></span
                      >
                    </label>
                  </div>
                </fieldset>
                <small v-if="hasBody"
                  >文稿已有正文。更换模式或研究方案请新建文稿。</small
                >
                <small v-else
                  >两种模式分别保留方案。切换后请核对研究方向并保存，原大纲需要重新确认。</small
                >
                <div class="inline">
                  <label
                    >正文语言<select v-model="draft.language">
                      <option value="zh">中文</option>
                      <option value="en">英文</option>
                    </select></label
                  >
                  <label
                    >引用格式<select v-model="draft.citation_style">
                      <option value="gbt7714">GB/T 7714</option>
                      <option value="ieee">IEEE</option>
                    </select></label
                  >
                </div>
                <div class="writing-head">
                  <h3>参考论文 · {{ draft.papers.length }}</h3>
                  <small v-if="hasBody"
                    >原始选文已锁定，可在编辑本章时查找和插入其他引用。</small
                  >
                  <button
                    type="button"
                    v-if="
                      !hasBody &&
                      papers.length > 1 &&
                      papers.length <= 200 &&
                      draft.papers.length < papers.length
                    "
                    @click="
                      draft.papers = [
                        ...new Set([
                          ...draft.papers,
                          ...papers.map((p) => p.id),
                        ]),
                      ]
                    "
                  >
                    全选课题论文
                  </button>
                </div>
                <LiteratureMap
                  v-if="draft.papers.length"
                  :project="project.id"
                  :selected="draft.papers"
                  :papers="papers"
                  @open="locate"
                />
                <p v-if="!papers.length">
                  当前课题还没有关联论文。<router-link :to="path"
                    >返回课题关联</router-link
                  >
                </p>
                <div class="scroll">
                  <label class="check" v-for="p in papers" :key="p.id"
                    ><input
                      type="checkbox"
                      :value="p.id"
                      :disabled="
                        hasBody ||
                        (draft.papers.length >= 200 &&
                          !draft.papers.includes(p.id))
                      "
                      v-model="draft.papers"
                    />{{ p.title }}</label
                  >
                </div>
                <div class="direction">
                  <div class="writing-head">
                    <h3>研究方向 · 单选</h3>
                    <button type="button" @click="discuss('direction')">
                      与 AI 讨论方向
                    </button>
                  </div>
                  <p>
                    AI 会围绕这个方向安排章节和写作要点。{{
                      directions.length
                        ? "切换方向后，请保存设置并重新生成或修改大纲。"
                        : "在「文献对比与创新」中生成假设或采用方案后，也可在这里选择。"
                    }}
                  </p>
                  <p v-if="selectedDirections.length > 1" role="alert">
                    原文稿选了多个方向，请重新选择一个。
                  </p>
                  <label class="check"
                    ><input
                      type="radio"
                      name="direction"
                      value=""
                      v-model="direction"
                    />以文稿标题为方向{{
                      draft.title ? " · " + draft.title : ""
                    }}</label
                  >
                  <label class="check"
                    ><input
                      type="radio"
                      name="direction"
                      value="custom"
                      v-model="direction"
                    />自定义研究方向</label
                  >
                  <textarea
                    v-if="custom"
                    v-model="draft.custom_direction"
                    required
                    maxlength="3000"
                    aria-label="自定义方向内容"
                    placeholder="描述你希望解决的问题、研究对象或方法…"
                    style="width: 100%"
                  ></textarea>
                  <div class="direction-list">
                    <div v-for="r in directions" :key="r.id">
                      <label class="check"
                        ><input
                          type="radio"
                          name="direction"
                          :value="r.id"
                          v-model="direction"
                        />{{ r.label }}</label
                      >
                      <details>
                        <summary>查看方向详情</summary>
                        <button
                          type="button"
                          :disabled="r.text.length > 3000"
                          @click="copyDirection(r.text)"
                        >
                          复制为自定义方向
                        </button>
                        {{ r.text }}
                      </details>
                    </div>
                  </div>
                </div>
                <section v-if="draft.kind" class="research-plan">
                  <div class="writing-head">
                    <h3>
                      {{ draft.kind === "empirical" ? "研究方案" : "综述方案" }}
                      · {{ filled }} / 7
                    </h3>
                    <button
                      type="button"
                      :disabled="!draft.id || settingsDirty || hasBody"
                      @click="discuss('plan')"
                    >
                      与 AI 完善方案
                    </button>
                  </div>
                  <p>
                    {{
                      draft.kind === "empirical"
                        ? "说明相对已有方法改了什么、如何验证。拟议创新点仍需查新和实验验证。"
                        : "说明按什么视角比较，如何处理证据冲突。无需填写个人实验。"
                    }}
                  </p>
                  <small
                    >可分次填写，保存后再讨论。确认大纲时一并确认当前方案。</small
                  >
                  <div class="plan-fields">
                    <label
                      v-for="(label, key) in planLabels[draft.kind]"
                      :key="key"
                    >
                      {{ label }}
                      <textarea
                        :disabled="hasBody"
                        v-model="currentPlan[key]"
                        rows="3"
                        maxlength="600"
                        :aria-label="label"
                        :placeholder="
                          key === 'contribution'
                            ? draft.kind === 'empirical'
                              ? '对比基线，说明拟改变的环节和预期机制'
                              : '不同研究之间，需要比较哪些条件？'
                            : '可手填或与 AI 讨论后采用'
                        "
                      ></textarea>
                    </label>
                  </div>
                  <PlanSearch :key="(draft.id || 'new') + draft.kind" />
                </section>
                <p v-if="missing.length" role="alert">
                  有 {{ missing.length }} 项已选成果不再可用。
                  <button
                    type="button"
                    @click="
                      draft.research = draft.research.filter(
                        (id) => !missing.includes(id),
                      )
                    "
                  >
                    取消选用失效项
                  </button>
                </p>
                <label class="requirements"
                  >写作要求（可选）<textarea
                    maxlength="2000"
                    v-model="draft.requirements"
                    placeholder="例如，只有公开数据，没有 GPU。保存后用于选题、大纲和正文讨论。"
                  ></textarea>
                </label>
                <h3>研究材料 · {{ draft.materials.length }}</h3>
                <p v-if="!latest.length">
                  可添加实验方案、数据表或图片。<button
                    type="button"
                    @click="tab = 'material'"
                  >
                    添加材料
                  </button>
                </p>
                <label v-for="m in latest" :key="m.id" class="binding"
                  >{{ m.name }}
                  <select
                    v-if="series(m.group_id).length"
                    :value="
                      series(m.group_id).find((v) =>
                        draft.materials.includes(v.id),
                      )?.id || ''
                    "
                    @change="
                      pick(
                        m.group_id,
                        ($event.target as HTMLSelectElement).value,
                      )
                    "
                  >
                    <option value="">不使用</option>
                    <option
                      v-for="v in series(m.group_id)"
                      :key="v.id"
                      :value="v.id"
                    >
                      第 {{ v.revision }} 版
                    </option></select
                  ><button type="button" v-else @click="inspectMaterial(m.id)">
                    核对材料
                  </button></label
                >
                <h3>对比结论 · 可多选 · 已选 {{ supporting.length }} 项</h3>
                <p>
                  选中的结论用于梳理相关工作、方法差异和研究空白，不改变研究方向。不选时，AI
                  不会读取历史对比结论。
                </p>
                <div v-if="comparisons.length" class="scroll">
                  <div v-for="r in comparisons" :key="r.id">
                    <label class="check"
                      ><input
                        type="checkbox"
                        v-model="draft.research"
                        :value="r.id"
                      />{{ r.label }}</label
                    >
                    <details>
                      <summary>查看结论</summary>
                      {{ r.text }}
                    </details>
                  </div>
                </div>
                <small v-if="setupIssue">{{ setupIssue }}</small>
                <div class="inline">
                  <button
                    type="submit"
                    :disabled="
                      !draft.kind ||
                      !draft.title.trim() ||
                      outlineDirty ||
                      selectedDirections.length > 1 ||
                      !!missing.length
                    "
                  >
                    {{ draft.id ? "保存设置" : "创建文稿" }}
                  </button>
                  <button
                    type="button"
                    class="accent"
                    :disabled="!!setupIssue"
                    @click="advance"
                  >
                    {{ outlineReady ? "下一步 · 设计大纲" : "保存并进入大纲" }}
                  </button>
                </div>
              </div>
              <template v-if="draft.id && step === 2">
                <p v-if="outlineDirty">请先保存大纲，再修改文稿设置。</p>
                <h2>
                  <button
                    type="button"
                    style="float: right; font-size: 14px"
                    @click="discuss('outline')"
                  >
                    讨论大纲</button
                  >写作大纲 ·
                  {{
                    outlineDirty
                      ? "未保存"
                      : savedOutline?.stale
                        ? "选材或设置已变更"
                        : savedOutline?.confirmed
                          ? "已确认"
                          : savedOutline
                            ? "待确认"
                            : "未生成"
                  }}
                </h2>
                <p v-if="draft.kind">
                  {{ modeName[draft.kind] }} ·
                  {{
                    currentPlan.contribution ||
                    (draft.kind === "empirical"
                      ? "拟议创新点尚未填写"
                      : "核心比较视角尚未填写")
                  }}
                </p>
                <p v-if="!direction">
                  确认大纲时将同时确认以「{{ draft.title }}」为研究方向。
                </p>
                <p v-if="settingsDirty">
                  请先保存文稿设置。保存后需重新核对大纲。
                </p>
                <p v-else-if="savedOutline?.stale">
                  请根据新设置核对并保存大纲，或重新生成。
                </p>
                <p v-else>
                  可用 AI 生成，也可手动添加 2 至 20 章。确认大纲不会生成正文。
                </p>
                <div class="inline">
                  <button
                    type="button"
                    class="accent"
                    :disabled="settingsDirty"
                    @click="updateOutline('generate')"
                  >
                    {{
                      generating
                        ? "正在生成…"
                        : chapters.length
                          ? "重新生成大纲"
                          : "AI 生成大纲"
                    }}
                  </button>
                  <button
                    type="button"
                    :disabled="settingsDirty || chapters.length >= 20"
                    @click="chapters.push({ title: '', focus: '' })"
                  >
                    <Plus />添加章节
                  </button>
                </div>
                <div
                  v-for="(chapter, i) in chapters"
                  :key="i"
                  class="chapter"
                  :inert="settingsDirty"
                >
                  <div class="inline">
                    <strong>第 {{ i + 1 }} 章</strong>
                    <button
                      type="button"
                      :disabled="!i"
                      @click="move(i, i - 1)"
                    >
                      上移
                    </button>
                    <button
                      type="button"
                      :disabled="i === chapters.length - 1"
                      @click="move(i, i + 1)"
                    >
                      下移
                    </button>
                    <button type="button" @click="removeChapter(i)">
                      移除
                    </button>
                  </div>
                  <input
                    v-model="chapter.title"
                    maxlength="150"
                    aria-label="章节标题"
                    placeholder="章节标题"
                  />
                  <textarea
                    v-model="chapter.focus"
                    maxlength="600"
                    aria-label="写作要点"
                    rows="2"
                    placeholder="写作要点、参考依据和待补充内容"
                  ></textarea>
                </div>
                <div class="inline">
                  <button type="button" :disabled="outlineDirty" @click="go(1)">
                    上一步 · 写作设置
                  </button>
                  <template v-if="chapters.length">
                    <button
                      type="button"
                      :disabled="
                        settingsDirty ||
                        !valid ||
                        (!outlineDirty && !savedOutline?.stale)
                      "
                      @click="updateOutline('save')"
                    >
                      保存大纲
                    </button>
                    <button
                      type="button"
                      class="accent"
                      :disabled="
                        settingsDirty ||
                        outlineDirty ||
                        !savedOutline ||
                        savedOutline.stale ||
                        (savedOutline.confirmed && directionReady)
                      "
                      @click="updateOutline('confirm')"
                    >
                      {{
                        savedOutline?.confirmed &&
                        directionReady &&
                        !outlineDirty
                          ? "大纲已确认"
                          : filled
                            ? "确认方案与大纲"
                            : "确认大纲"
                      }}
                    </button>
                    <button
                      v-if="bodyReady"
                      type="button"
                      class="accent"
                      @click="go(3)"
                    >
                      下一步 · 撰写正文
                    </button>
                  </template>
                </div>
              </template>
            </div>
            <button
              v-if="step === 3"
              type="button"
              :disabled="bodyEditing"
              @click="go(2)"
            >
              上一步 · 设计大纲
            </button>
            <WritingBody
              v-show="step === 3"
              v-if="draft.id && db.user && draft.lock_version"
              :key="draft.id"
              :id="draft.id"
              :user="db.user.id"
              :version="draft.lock_version"
              :language="draft.language"
              :chapters="savedOutline?.chapters || []"
              :ready="bodyReady"
              :dirty="settingsDirty || outlineDirty"
              @body="hasBody = $event"
              @lock="writingLocked = $event"
              @editing="bodyEditing = $event"
              @refresh="syncDraft"
            /></form
        ></template>
        <template v-else>
          <div class="list">
            <input
              hidden
              type="file"
              ref="fileInput"
              accept=".txt,.md,.pdf,.docx,.xlsx,.csv,.png,.jpg,.jpeg"
              @change="upload"
            />
            <button class="accent" @click="fileInput?.click()">
              <Upload />上传材料
            </button>
            <button class="outline-btn" @click="addText">
              <Plus />录入文字
            </button>
            <button
              class="entry"
              v-for="m in latest"
              :key="m.id"
              :aria-pressed="m.group_id === detail?.group_id"
              @click="open(m.id)"
            >
              {{ m.name
              }}<small
                >{{ labels[m.kind] }} · 第 {{ m.revision }} 版 ·
                {{
                  m.pending ? "解析中" : m.ready ? "可选用" : "待核对"
                }}</small
              >
            </button>
          </div>
          <form v-if="adding" @submit.prevent="create()">
            <h2>录入文字</h2>
            <label
              >材料用途<select v-model="materialRole">
                <option
                  v-for="(label, key) in materialRoles"
                  :key="key"
                  :value="key"
                >
                  {{ label }}
                </option>
              </select></label
            >
            <p>
              个人观点按假设处理。只有实验记录中的实测数据可用于报告个人结果。
            </p>
            <label
              >材料名称<input
                required
                maxlength="255"
                v-model.trim="name" /></label
            ><label
              >研究内容<textarea
                required
                maxlength="100000"
                v-model.trim="text"
              /></label
            ><button class="accent">保存材料</button>
          </form>
          <section v-else-if="!detail">
            <h2>课题研究材料</h2>
            <p>
              选择一份材料查看内容，或上传
              TXT、MD、Word（DOCX）、PDF、Excel（XLSX）、CSV、PNG 和 JPEG 文件。
            </p>
            <p>
              文件在本地解析，与论文原件共用空间。扫描件需单独授权才能发送给
              MinerU。
            </p>
          </section>
          <form v-else @submit.prevent="update">
            <h2>{{ detail.name }}</h2>
            <div class="inline">
              <select
                aria-label="材料版本"
                :value="detail.id"
                @change="open(($event.target as HTMLSelectElement).value)"
              >
                <option
                  v-for="v in materials.filter(
                    (m) => m.group_id === detail?.group_id,
                  )"
                  :key="v.id"
                  :value="v.id"
                >
                  第 {{ v.revision }} 版
                </option>
              </select>
              <button type="button" v-if="detail.has_file" @click="download">
                <Download />原件
              </button>
            </div>
            <p v-if="!current">历史版本只读，文稿可继续引用。</p>
            <p v-if="detail.content.warning">{{ detail.content.warning }}</p>
            <button
              v-if="detail.kind === 'scan' && current"
              class="outline-btn"
              type="button"
              @click="scan"
            >
              {{ detail.pending ? "查询解析进度" : "使用 MinerU 解析" }}
            </button>
            <template v-if="detail.kind === 'image'"
              ><img v-if="image" :src="image" alt="材料预览" />
              <p>图片可直接选用。写作时仅使用手动填写的图题和说明。</p>
              <label
                >图题<input
                  v-model="caption"
                  maxlength="300"
                  :disabled="!current" /></label
            ></template>
            <template v-if="detail.content.sheets">
              <div class="inline">
                <label
                  >工作表<select
                    :disabled="!current"
                    v-model="map.sheet"
                    @change="changeSheet"
                  >
                    <option v-for="(_, s) in detail.content.sheets" :key="s">
                      {{ s }}
                    </option>
                  </select></label
                >
                <label
                  >表头行<input
                    type="number"
                    min="1"
                    :max="rows.length - 1"
                    required
                    :disabled="!current"
                    v-model.number="map.header"
                /></label>
              </div>
              <div class="scroll">
                <table>
                  <tbody>
                    <tr
                      v-for="(row, i) in rows.slice(offset, offset + 30)"
                      :key="i"
                      :class="{ head: offset + i + 1 === map.header }"
                    >
                      <th>{{ offset + i + 1 }}</th>
                      <td
                        v-for="(v, j) in row"
                        :key="j"
                        :title="column(j + 1) + (offset + i + 1)"
                        :class="{ chosen: j + 1 === map.column }"
                      >
                        {{ v ?? "待补充" }}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <div class="inline">
                <label
                  >指标列<select
                    required
                    v-model="map.column"
                    :disabled="!current"
                  >
                    <option
                      v-for="(v, j) in headers"
                      :key="j"
                      :disabled="!v"
                      :value="j + 1"
                    >
                      {{ column(j + 1) }} · {{ v }}
                    </option>
                  </select></label
                ><label
                  >指标名称<input
                    required
                    v-model.trim="map.metric"
                    maxlength="100"
                    :disabled="!current" /></label
                ><label
                  >单位<input
                    required
                    placeholder="如 %、无量纲"
                    maxlength="50"
                    v-model.trim="map.unit"
                    :disabled="!current"
                /></label>
              </div>
            </template>
            <div class="scroll" v-if="detail.content.segments">
              <p
                v-for="(s, i) in detail.content.segments.slice(
                  offset,
                  offset + 30,
                )"
                :key="i"
              >
                <small>{{
                  s.page
                    ? "第 " + s.page + " 页"
                    : s.paragraph
                      ? "第 " + s.paragraph + " 段"
                      : s.table
                        ? "表 " + s.table + " 第 " + s.row + " 行"
                        : "页码未知"
                }}</small>{{ s.text }}
              </p>
            </div>
            <div class="inline" v-if="size > 30">
              <button type="button" :disabled="!offset" @click="offset -= 30">
                上一页</button
              >{{ offset + 1 }}–{{ Math.min(size, offset + 30) }} / {{ size
              }}<button
                type="button"
                :disabled="offset + 30 >= size"
                @click="offset += 30"
              >
                下一页
              </button>
            </div>
            <label
              >材料用途<select v-model="materialRole" :disabled="!current">
                <option
                  v-for="(label, key) in materialRoles"
                  :key="key"
                  :value="key"
                >
                  {{ label }}
                </option>
              </select></label
            >
            <p>
              上传材料默认为研究笔记。实测数据请选择实验记录，保存后在文稿中选用新版本。
            </p>
            <label
              >{{ detail.kind === "text" ? "研究内容" : "手动说明或补录"
              }}<textarea
                maxlength="100000"
                :disabled="!current"
                v-model="text"
              />
            </label>
            <button class="accent" v-if="current">
              {{ detail.kind === "table" ? "确认表格并保存" : "保存新版本" }}
            </button>
          </form>
        </template>
      </fieldset>
    </div>
    <WritingChat
      v-if="db.user"
      :key="draft.id || 'new'"
      ref="assistant"
      :user="db.user.id"
      :id="draft.id"
      :version="draft.lock_version"
      :kind="draft.kind"
      :papers="draft.papers.length"
      :paper-titles="
        draft.papers.map(
          (id) =>
            papers.find((p) => p.id === id)?.title || '论文已失效，请核对选材',
        )
      "
      :dirty="busy || settingsDirty || outlineDirty"
      :chapters="savedOutline?.chapters || []"
      :confirmed="
        !!savedOutline?.confirmed &&
        !savedOutline.stale &&
        directionReady &&
        !settingsDirty &&
        !outlineDirty
      "
      :visible="opened && tab === 'draft'"
      @close="opened = false"
      @adopt="adopt"
      @locate="locate"
    />
  </main>
</template>

<style scoped>
.writing {
  width: 100%;
  max-width: 1140px;
  margin: 0 auto;
  color: #203933;
  overflow-wrap: anywhere;
}
h1 {
  font-size: 26px;
  font-weight: 650;
  margin: 14px 0;
}
h2 {
  font-size: 20px;
  font-weight: 650;
}
h3 {
  font-weight: 600;
  margin-top: 8px;
}
button,
.back,
nav,
.inline,
.check,
.binding {
  display: flex;
  align-items: center;
  gap: 8px;
}
button,
a {
  color: #176859;
  font-weight: 550;
}
button:disabled {
  opacity: 0.55;
}
svg {
  width: 17px;
  height: 17px;
  flex: none;
}
nav {
  border-bottom: 1px solid #dae4e1;
  gap: 26px;
  margin-bottom: 24px;
}
nav button {
  padding: 10px 0;
  color: #60716d;
  border-bottom: 2px solid transparent;
}
nav [aria-pressed="true"] {
  border-color: #176859;
  color: #176859;
}
fieldset {
  display: grid;
  grid-template-columns: 245px minmax(0, 1fr);
  gap: 32px;
  min-width: 0;
}
.list,
.chapter,
form,
section,
label {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}
form,
section {
  gap: 17px;
  max-width: 780px;
  background: white;
  border: 1px solid #dce6e2;
  padding: 24px;
  border-radius: 12px;
  align-self: start;
}
.entry,
.accent {
  border-radius: 7px;
  padding: 10px 14px;
}
.entry {
  display: block;
  text-align: left;
  color: #233d37;
}
.entry:hover,
.entry[aria-pressed="true"],
.chosen {
  background: #e6f3ef;
}
.accent {
  background: #156353;
  color: white;
  justify-content: center;
}
.settings {
  display: flex;
  flex-direction: column;
  gap: 17px;
  min-width: 0;
}
.chapter {
  border-top: 1px solid #dce6e2;
  padding-top: 14px;
}
.chapter strong {
  margin-right: auto;
}
[inert],
button:disabled {
  opacity: 0.58;
}
.settings > .accent {
  align-self: start;
}
.inline {
  flex-wrap: wrap;
  gap: 12px;
}
.inline label {
  flex: 1 1 135px;
}
.inline select {
  max-width: 100%;
}
.modes {
  display: block;
  border: none;
  margin: 0;
  padding: 0;
  min-width: 0;
}
.modes legend {
  font-weight: 600;
  margin-bottom: 9px;
}
.mode-options,
.plan-fields {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(245px, 100%), 1fr));
  gap: 12px;
}
.mode-options {
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
.steps {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
  scroll-margin-top: 80px;
}
.steps button {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  padding: 12px 4px;
  border-radius: 9px;
  background: #f1f6f5;
  color: #215648;
}
.steps span {
  border: 1px solid currentColor;
  border-radius: 50%;
  width: 22px;
  line-height: 22px;
}
.steps [aria-current] {
  background: #156353;
  color: white;
}
.mode-options label {
  display: flex;
  flex-direction: row;
  align-items: flex-start;
  gap: 10px;
  border: 1px solid #cbdad6;
  padding: 14px;
  border-radius: 10px;
  cursor: pointer;
}
.mode-options label:has(:checked) {
  border-color: #156353;
  background: #eef8f4;
  color: #13594b;
}
.mode-options input {
  accent-color: #156353;
  width: auto;
}
.mode-options small {
  display: block;
  margin-top: 5px;
}
.research-plan {
  min-width: 0;
  overflow-wrap: anywhere;
}
.plan-fields {
  margin: 14px 0;
}
.plan-fields label {
  display: grid;
  gap: 6px;
  min-width: 0;
}
.plan-fields textarea {
  box-sizing: border-box;
  width: 100%;
  resize: vertical;
  font-weight: 400;
}
.plan-fields label:nth-child(4) {
  grid-column: 1/-1;
}
.direction {
  background: #f3f8f6;
  border-radius: 10px;
  padding: 16px;
  overflow-wrap: anywhere;
}
.direction p {
  font-size: 14px;
  margin: 6px 0;
}
.direction-list details {
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.direction label {
  cursor: pointer;
  align-items: baseline;
  gap: 9px;
}
.direction input {
  accent-color: #156353;
  flex-shrink: 0;
}
.direction label:has(:checked) {
  color: #156353;
  font-weight: 600;
}
.settings details {
  white-space: pre-line;
  font-size: 14px;
  line-height: 1.7;
  padding-left: 22px;
}
.settings summary {
  color: #156353;
  cursor: pointer;
}
.settings [role="alert"] {
  color: #984620;
}
input:not([type="checkbox"], [type="radio"], [hidden]),
textarea,
select {
  background: white;
  border: 1px solid #cad8d4;
  border-radius: 6px;
  padding: 8px 10px;
  min-width: 0;
}
textarea {
  min-height: 115px;
  resize: vertical;
}
p,
small {
  color: #60736e;
  line-height: 1.7;
  white-space: pre-wrap;
}
small {
  display: block;
  font-size: 12px;
  margin-top: 4px;
}
.scroll {
  max-height: 320px;
  overflow: auto;
}
.check,
.binding {
  flex-direction: row;
  padding: 6px 0;
}
.binding {
  justify-content: space-between;
}
table {
  min-width: 100%;
  border-collapse: collapse;
}
td,
th {
  border: 1px solid #dee7e4;
  padding: 7px 10px;
  white-space: nowrap;
}
.head,
th {
  background: #f2f6f4;
  font-weight: 600;
}
img {
  max-height: 360px;
  object-fit: contain;
}
@media (max-width: 820px) {
  .steps button {
    flex-direction: column;
    font-size: 13px;
  }
  .mode-options label {
    padding: 9px;
    gap: 5px;
  }
  fieldset {
    grid-template-columns: minmax(0, 1fr);
    gap: 16px;
  }
  .list {
    max-height: 235px;
    overflow: auto;
  }
  form,
  section {
    padding: 16px;
  }
}
.work {
  min-width: 0;
}
.writing-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}
.writing.split {
  visibility: hidden;
  max-width: 1560px;
  display: grid;
  grid-template-columns: minmax(0, 1.85fr) minmax(335px, 1fr);
  gap: 22px;
}
.split fieldset {
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}
.split .list {
  flex-direction: row;
  overflow: auto;
  max-height: 135px;
}
.split .list button {
  flex: none;
  max-width: 230px;
  overflow-wrap: anywhere;
}
.split form {
  max-width: none;
}
@media (max-width: 1119px) {
  .writing.split {
    display: block;
  }
  .writing.split .work {
    visibility: hidden;
  }
}
</style>
