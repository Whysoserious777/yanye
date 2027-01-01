<script setup lang="ts">
import { computed, ref } from "vue"
import { ElMessage, ElMessageBox } from "element-plus"
import { api, errorText } from "../app/data"
import { withModel, readSettings } from "../app/models"
import { order, reference, type Source, type Chapter } from "./documentBlocks"
import ChapterView from "./ChapterView.vue"
const props = defineProps<{
  base: string
  user: string
  version: number
  index: number
  title: string
  disabled: boolean
  busy: boolean
}>()
const emit = defineEmits<{ changed: []; busy: [value: boolean] }>()
type Revision = {
  id: string
  name: string
  version: number
  kind: string
  created_at: string
}
type Detail = Revision & {
  title: string
  blocks: Chapter[]
  references: Record<string, Source>
  style: string
  papers: string[]
  index: number
  original: string
  candidate: Chapter
}
const rows = ref<Revision[]>([]),
  detail = ref<Detail>(),
  open = ref(false),
  format = ref("docx")
const config = computed(() => ({
  headers: { "If-Match": String(props.version) },
}))
const historyNumbers = computed(() =>
  detail.value?.blocks ? order(detail.value.blocks, detail.value.papers) : [],
)
async function run(fn: () => Promise<void>) {
  if (props.busy) return
  emit("busy", true)
  try {
    await fn()
  } catch (e) {
    if (e !== "cancel" && e !== "close") ElMessage.error(errorText(e))
  } finally {
    emit("busy", false)
  }
}
async function save() {
  const { value } = await ElMessageBox.prompt(
    "为当前整篇文稿命名",
    "保存版本",
    { inputPattern: /^.{1,100}$/, inputErrorMessage: "请输入 1 至 100 字" },
  )
  await api.post(props.base + "/revisions", { name: value }, config.value)
  ElMessage.success("已保存命名版本")
}
async function history() {
  rows.value = (await api.get(props.base + "/revisions")).data
  detail.value = undefined
  open.value = true
}
async function show(r: Revision) {
  detail.value = (await api.get(props.base + "/revisions/" + r.id)).data
}
async function propose() {
  const index = props.index,
    v = props.version
  const { value } = await ElMessageBox.prompt(
    "将发送本章、原文证据、研究方案与其他章节摘要，调用一次写作模型。生成后可先比较两稿。",
    "重写「" + props.title + "」",
    {
      inputType: "textarea",
      inputValue: "加强论证，保留原有事实和引用，避免与前文重复。",
      confirmButtonText: "生成候选稿",
    },
  )
  const url = props.base + "/chapters/" + index
  const { data: p } = await api.post(
    url + "/preview",
    { instruction: value },
    config.value,
  )
  const profile = (await readSettings(props.user)).items.find(
    (x) => x.id === p.profile_id && x.revision === p.revision,
  )
  if (!profile) throw new Error("写作模型已变化，请检查设置")
  const candidate = await withModel<Detail>(
    props.user,
    profile,
    url + "/regenerate",
    { instruction: value, confirmed: true, preview_id: p.preview_id },
    200000,
    v,
  )
  rows.value = [candidate]
  detail.value = candidate
  open.value = true
}
async function apply(d: Detail) {
  const v = props.version
  const preview = d.kind === "preview"
  await ElMessageBox.confirm(
    preview
      ? "仅替换第 " + d.index + " 章，替换前将备份整稿。"
      : "将恢复《" +
          d.title +
          "》的 " +
          d.blocks.length +
          " 章正文、摘要与关键词、文稿标题、语言与引用格式。当前整稿会自动备份。",
    preview ? "确认替换章节" : "确认恢复版本",
    { confirmButtonText: preview ? "备份并替换" : "备份并恢复" },
  )
  if (v !== props.version) throw new Error("文稿已变化，请重新核对")
  if (preview)
    await api.post(
      props.base + "/chapters/" + d.index + "/apply",
      { preview_id: d.id, confirmed: true },
      config.value,
    )
  else
    await api.post(
      "/revisions/" + d.id + "/restore",
      { confirmed: true },
      config.value,
    )
  open.value = false
  emit("changed")
}
async function download(rid?: string) {
  const f = format.value
  try {
    const { data } = await api.post(
      props.base + "/export",
      { format: f, revision_id: rid },
      { ...config.value, responseType: "blob", timeout: 120000 },
    )
    const url = URL.createObjectURL(data),
      a = document.createElement("a")
    a.href = url
    a.download =
      (rid ? "历史文稿" : "当前文稿") + "." + (f === "latex" ? "zip" : f)
    a.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 10000)
  } catch (e) {
    const blob = (e as { response?: { data?: Blob } }).response?.data
    if (blob instanceof Blob)
      throw new Error(JSON.parse(await blob.text()).message || "下载失败")
    throw e
  }
}
</script>
<template>
  <div class="actions">
    <button type="button" :disabled="disabled || busy" @click="run(propose)">
      AI 重写本章
    </button>
    <button type="button" :disabled="disabled || busy" @click="run(save)">
      命名版本
    </button>
    <button type="button" :disabled="busy" @click="run(history)">
      历史与预览
    </button>
    <select v-model="format" aria-label="导出格式">
      <option value="docx">Word</option>
      <option value="pdf">PDF</option>
      <option value="md">Markdown</option>
      <option value="latex">LaTeX 源码包</option>
    </select>
    <button
      type="button"
      :disabled="busy || disabled"
      @click="run(() => download())"
    >
      下载整稿
    </button>
    <span v-if="busy" role="status">处理中…</span>
  </div>
  <el-dialog
    v-model="open"
    title="历史版本与重写预览"
    width="min(1080px, 94vw)"
    append-to-body
  >
    <section class="versions">
      <aside>
        <p v-if="!rows.length">暂无版本，点击「命名版本」保存当前整稿。</p>
        <button
          v-for="r in rows"
          :key="r.id"
          type="button"
          :disabled="busy"
          :aria-pressed="r.id === detail?.id"
          @click="run(() => show(r))"
        >
          {{ r.name
          }}<small
            >{{ new Date(r.created_at).toLocaleString() }} · v{{
              r.version
            }}</small
          >
        </button>
      </aside>
      <div v-if="detail" class="detail">
        <template v-if="detail.kind === 'preview'">
          <p v-if="version !== detail.version">
            正文已更新，此候选稿仅供查看。
          </p>
          <button
            type="button"
            :disabled="busy || disabled || version !== detail.version"
            @click="run(() => apply(detail!))"
          >
            采用候选稿
          </button>
          <button type="button" @click="open = false">保留原文</button>
          <div class="compare">
            <section>
              <strong>原文</strong>
              <p>{{ detail.original }}</p>
            </section>
            <section>
              <strong>候选稿</strong>
              <p>{{ detail.candidate.text }}</p>
            </section>
          </div></template
        >
        <template v-else
          ><div class="actions">
            <button
              type="button"
              :disabled="busy || disabled"
              @click="run(() => apply(detail!))"
            >
              恢复此版本
            </button>
            <select v-model="format" aria-label="历史稿格式">
              <option value="docx">Word</option>
              <option value="pdf">PDF</option>
              <option value="md">Markdown</option>
              <option value="latex">LaTeX 源码包</option>
            </select>
            <button
              type="button"
              :disabled="busy"
              @click="run(() => download(detail!.id))"
            >
              下载此版本
            </button>
          </div>
          <h2>{{ detail.title }}</h2>
          <section v-for="(b, i) in detail.blocks" :key="i">
            <h3>{{ b.title }}</h3>
            <ChapterView
              :block="b"
              :papers="detail.papers"
              :numbers="historyNumbers"
            />
          </section>
          <h3 v-if="historyNumbers.length">参考文献</h3>
          <p v-for="(id, i) in historyNumbers" :key="id">
            [{{ i + 1 }}] {{ reference(detail.references[id], detail.style) }}
          </p>
        </template>
      </div>
      <p v-else-if="rows.length">选择版本查看内容</p>
    </section></el-dialog
  >
</template>
<style scoped>
.actions {
  display: flex;
  gap: 7px;
  flex-wrap: wrap;
  margin: 10px 0;
  align-items: center;
}
button,
select {
  border: 1px solid #cddfd9;
  background: white;
  border-radius: 7px;
  padding: 8px;
  color: #195747;
  cursor: pointer;
  max-width: 100%;
}
button:disabled {
  opacity: 0.5;
  cursor: default;
}
.versions,
.compare {
  display: grid;
  gap: 16px;
  grid-template-columns: minmax(150px, 25%) minmax(0, 1fr);
  overflow-wrap: anywhere;
}
aside,
.detail {
  overflow: auto;
  max-height: 65vh;
}
aside button {
  display: block;
  text-align: left;
  width: 100%;
  margin-bottom: 6px;
}
small {
  display: block;
  margin-top: 6px;
}
button[aria-pressed="true"] {
  background: #e0f1eb;
}
.compare {
  grid-template-columns: 1fr 1fr;
  line-height: 1.85;
  margin-top: 14px;
}
.compare p {
  white-space: pre-wrap;
}
@media (max-width: 700px) {
  .versions,
  .compare {
    grid-template-columns: 1fr;
  }
  aside {
    max-height: 130px;
  }
}
</style>
