<script setup lang="ts">
import { ref, watch, onBeforeUnmount, toRaw } from "vue"
import { api, errorText } from "../app/data"
import {
  type Chapter,
  type Catalog,
  type NodeKind,
  type Part,
  parts,
  numbered,
} from "./documentBlocks"
import PlanSearch from "./PlanSearch.vue"
const props = defineProps<{
  base: string
  index: number
  block: Chapter
  catalog: Catalog
  language: string
  numbers: string[]
}>()
const emit = defineEmits<{ finish: [] }>()
const title = ref(props.block.title)
const sources = ref([
  ...new Set([
    ...props.numbers,
    ...props.catalog.papers,
    ...(props.block.sources ?? []),
  ]),
])
const nodes = ref<Part[]>(
  parts(props.block).map((n) => ({
    ...structuredClone(toRaw(n)),
    text:
      n.kind === "paragraph"
        ? numbered(
            n.text,
            props.block.sources ?? props.catalog.papers,
            sources.value,
          )
        : n.text,
  })),
)
let version = props.catalog.version,
  timer = 0,
  closed = false
const pending = ref(false),
  saving = ref(false),
  message = ref(""),
  error = ref("")
const kinds: Record<NodeKind, string> = {
  paragraph: "正文",
  h2: "二级标题",
  h3: "三级标题",
  figure: "插图",
  formula: "公式",
  table: "表格",
}
const current = ref(0),
  pos = ref(0),
  sentence = ref(""),
  selected = ref("")
type Hit = { id: string; title: string; text: string; page?: number }
const hits = ref<Hit[]>([]),
  scope = ref(""),
  finding = ref(false)
function capture(e: Event, i: number) {
  const t = e.target as HTMLTextAreaElement
  current.value = i
  pos.value = t.selectionEnd
  const text = t.value.slice(t.selectionStart, t.selectionEnd)
  if (text !== sentence.value) {
    hits.value = []
    scope.value = ""
  }
  sentence.value = text
}
async function search(range: string) {
  finding.value = true
  const q = sentence.value
  scope.value = ""
  hits.value = []
  try {
    const { data } = await api.post(
      props.base + "/citations/suggest",
      { sentence: q, scope: range },
      { timeout: 90000 },
    )
    if (sentence.value === q) {
      scope.value =
        (range === "library" ? "个人库" : "当前课题") +
        " · " +
        data.count +
        " 篇"
      hits.value = data.items
    }
  } catch (e) {
    error.value = errorText(e)
  } finally {
    finding.value = false
  }
}
function insert(id: string) {
  const n = nodes.value[current.value]
  if (n?.kind !== "paragraph") return
  if (id && !sources.value.includes(id)) sources.value.push(id)
  const mark = id
    ? "[" + (sources.value.indexOf(id) + 1) + "]"
    : props.language === "en"
      ? "[Evidence needed]"
      : "【待补证据】"
  const at = pos.value
  n.text = n.text.slice(0, at) + mark + n.text.slice(at)
  pos.value += mark.length
}
function add(kind: NodeKind, i: number) {
  const n: Part = { kind, text: "" }
  if (kind === "table")
    n.rows = [
      ["", ""],
      ["", ""],
    ]
  nodes.value.splice(i + 1, 0, n)
  current.value = i + 1
  pos.value = 0
  sentence.value = ""
  hits.value = []
}
function removePart(i: number) {
  nodes.value.splice(i, 1)
  current.value = 0
  pos.value = 0
  sentence.value = ""
  hits.value = []
}
function move(i: number, d: number) {
  const dest = i + d
  const n = nodes.value[i]
  nodes.value[i] = nodes.value[dest]
  nodes.value[dest] = n
  current.value = dest
  pos.value = 0
  sentence.value = ""
  hits.value = []
}
function delay() {
  window.clearTimeout(timer)
  timer = window.setTimeout(() => save(false), 1400)
}
watch(
  [title, nodes],
  () => {
    pending.value = true
    message.value = "有未保存修改"
    delay()
  },
  { deep: true, flush: "sync" },
)
function chapterPayload() {
  // 编辑器保留全文可选文献，提交时仅保存本章实际引用并同步换算编号。
  const used = new Set<string>()
  for (const n of nodes.value) {
    if (n.kind !== "paragraph") continue
    for (const match of n.text.matchAll(/\[([0-9]{1,8})\]/g)) {
      const id = sources.value[Number(match[1]) - 1]
      if (id) used.add(id)
    }
  }
  const sourcesInChapter = sources.value.filter(id => used.has(id))
  return {
    title: title.value,
    sources: sourcesInChapter,
    nodes: nodes.value.map(n => n.kind === "paragraph"
      ? {...n, text: numbered(n.text, sources.value, sourcesInChapter)} : n),
  }
}
async function save(finish: boolean) {
  window.clearTimeout(timer)
  if (saving.value) return
  if (!pending.value) {
    if (finish) emit("finish")
    return
  }
  saving.value = true
  pending.value = false
  error.value = ""
  try {
    const { data } = await api.put(
      props.base + "/chapters/" + props.index,
      chapterPayload(),
      { headers: { "If-Match": String(version) } },
    )
    version = data.version
    if (pending.value) delay()
    else {
      message.value = "草稿已自动保存"
      if (finish && !closed) emit("finish")
    }
  } catch (e) {
    pending.value = true
    error.value = errorText(e)
    message.value = "尚未保存，请保留本页内容"
  } finally {
    saving.value = false
  }
}
function protect(e: BeforeUnloadEvent) {
  if (pending.value || saving.value) {
    e.preventDefault()
    e.returnValue = ""
  }
}
window.addEventListener("beforeunload", protect)
onBeforeUnmount(() => {
  closed = true
  window.clearTimeout(timer)
  window.removeEventListener("beforeunload", protect)
})
</script>
<template>
  <div class="edit" @keydown.enter.stop>
    <div class="row">
      <button
        type="button"
        class="primary"
        :disabled="saving"
        @click="save(true)"
      >
        保存本章</button
      ><button type="button" :disabled="saving" @click="emit('finish')">
        {{ pending ? "放弃未保存修改" : "退出编辑" }}</button
      ><small role="status">{{ saving ? "保存中…" : message }}</small>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <input
      v-model="title"
      maxlength="150"
      aria-label="章标题"
      class="title"
      @keydown.enter.prevent
    />
    <div v-for="(n, i) in nodes" :key="i" class="part">
      <div class="row">
        <strong>{{ kinds[n.kind] }}</strong>
        <button type="button" :disabled="!i" @click="move(i, -1)">上移</button
        ><button
          type="button"
          :disabled="i === nodes.length - 1"
          @click="move(i, 1)"
        >
          下移
        </button>
        <button
          type="button"
          :disabled="nodes.length < 2"
          @click="removePart(i)"
        >
          移除此块
        </button>
        <select
          aria-label="在下方插入"
          value=""
          @change="
            (e) => {
              const t = e.target as HTMLSelectElement
              add(t.value as NodeKind, i)
              t.value = ''
            }
          "
        >
          <option disabled value="">＋ 在下方插入</option>
          <option v-for="(label, k) in kinds" :key="k" :value="k">
            {{ label }}
          </option>
        </select>
      </div>
      <template v-if="n.kind === 'table' && n.rows"
        ><div class="grid">
          <table>
            <tbody>
              <tr v-for="(r, j) in n.rows" :key="j">
                <td v-for="(_, k) in r" :key="k">
                  <input
                    v-model="r[k]"
                    :aria-label="j + 1 + '行' + (k + 1) + '列'"
                    maxlength="500"
                    @keydown.enter.prevent
                  />
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <button
          type="button"
          :disabled="n.rows.length >= 100"
          @click="n.rows.push(n.rows[0].map(() => ''))"
        >
          加一行
        </button>
        <button
          type="button"
          :disabled="n.rows[0].length >= 12"
          @click="n.rows.forEach((r) => r.push(''))"
        >
          加一列
        </button></template
      >
      <template v-else>
        <select
          v-if="n.kind === 'figure'"
          v-model="n.material"
          aria-label="选择图片"
        >
          <option :value="undefined">从当前课题的图片材料中选择</option>
          <option v-for="f in catalog.figures" :key="f.id" :value="f.id">
            {{ f.name }}
          </option>
        </select>
        <textarea
          v-model="n.text"
          :aria-label="n.kind === 'paragraph' ? '本章正文' : kinds[n.kind]"
          :rows="
            n.kind === 'paragraph'
              ? Math.min(24, Math.max(5, Math.ceil(n.text.length / 40)))
              : 2
          "
          :placeholder="
            n.kind === 'figure'
              ? '填写插图说明'
              : n.kind === 'formula'
                ? '基础算式或单分式，例如 x=1/2'
                : kinds[n.kind]
          "
          @select="capture($event, i)"
          @click="capture($event, i)"
          @keyup="capture($event, i)"
          @input="capture($event, i)"
        ></textarea>
      </template>
      <div v-if="current === i && n.kind === 'paragraph'" class="cite">
        <div class="row">
          <select v-model="selected" aria-label="选择引用论文">
            <option value="">选择引用论文</option>
            <option v-for="(id, j) in sources" :key="id" :value="id">
              [{{ j + 1 }}]
              {{
                catalog.references[id]?.title ||
                hits.find((h) => h.id === id)?.title ||
                "新引用"
              }}
            </option></select
          ><button
            type="button"
            :disabled="!selected"
            @click="insert(selected)"
          >
            插入引用</button
          ><button type="button" @click="insert('')">标记待补证据</button>
        </div>
        <small
          >编辑时编号固定，退出后按全文首次引用顺序更新。选中一句话可查原文。</small
        >
        <div class="row">
          <button
            type="button"
            :disabled="
              finding || sentence.trim().length < 2 || sentence.length > 1000
            "
            @click="search('project')"
          >
            查当前课题</button
          ><button
            type="button"
            :disabled="
              finding || sentence.trim().length < 2 || sentence.length > 1000
            "
            @click="search('library')"
          >
            搜索个人论文库
          </button>
        </div>
        <p v-if="finding">正在核对原文…</p>
        <p v-if="scope">
          {{ scope }} ·
          {{
            hits.length
              ? "请核对原文是否支持所选句子"
              : "待补证据，未找到匹配原文"
          }}
        </p>
        <details v-for="(h, j) in hits" :key="j">
          <summary>
            {{ h.title }} {{ h.page ? " · 第 " + h.page + " 页" : "" }}
          </summary>
          <p>{{ h.text }}</p>
          <button type="button" @click="insert(h.id)">核对后插入</button>
        </details>
        <PlanSearch />
      </div>
    </div>
  </div>
</template>
<style scoped>
.edit,
.part,
.cite {
  display: grid;
  gap: 10px;
  min-width: 0;
}
.part {
  padding: 12px;
  border: 1px solid #dce5eb;
  border-radius: 10px;
}
.row {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.edit :is(select, button, textarea, input) {
  max-width: 100%;
  border: 1px solid #cedae3;
  padding: 7px;
  border-radius: 7px;
  background: white;
  color: #284152;
  font: inherit;
  box-sizing: border-box;
}
.edit button {
  cursor: pointer;
}
.edit button:disabled {
  opacity: 0.5;
}
.edit .primary {
  background: #096b65;
  color: white;
}
.edit textarea,
.title {
  width: 100%;
  line-height: 1.9;
  resize: vertical;
}
.edit .title {
  font-size: 18px;
  font-weight: 600;
}
.cite {
  background: #f4f8fa;
  padding: 10px;
  overflow-wrap: anywhere;
}
.grid {
  overflow: auto;
}
.grid input {
  min-width: 85px;
  width: 100%;
}
[role="alert"] {
  color: #963617;
}
</style>
