<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, shallowRef, nextTick } from "vue"
import PdfSheet from "./PdfSheet.vue"
import {
  ChevronLeft,
  ChevronRight,
  Minus,
  Plus,
  ArrowLeft,
  Download,
} from "lucide-vue-next"
import { api, useLibrary, errorText, type Paper } from "../app/data"
import Translation from "./Translation.vue"
import ParsePanel from "./ParsePanel.vue"
import IndexPanel from "./IndexPanel.vue"
import SummaryPanel from "./SummaryPanel.vue"
import QaPanel from "./QaPanel.vue"
import { validBox } from "./reading"
import Sample from "../shared/Sample.vue"
import type { PDFDocumentLoadingTask, PDFDocumentProxy } from "pdfjs-dist"
const parsed = ref(false)
const props = defineProps<{ paper: Paper; version: string; initialPage?: number; initialBox?: number[] | null }>()
defineEmits<{ close: [] }>()
const db = useLibrary()
const sample = db.demo && !db.files.has(props.version)
const pdf = shallowRef<PDFDocumentProxy>()
const textLayer = shallowRef<typeof import("pdfjs-dist").TextLayer>()
const page = ref(1),
  draft = ref("1"),
  scale = ref(1),
  width = ref(0),
  ratio = ref(1.414)
const host = ref<HTMLDivElement>(),
  stack = ref<HTMLDivElement>()
const status = ref(sample ? "" : "正在加载文档…"),
  url = ref("")
const parseTick = ref(0)
const selection = ref<{ text: string; page_no: number | null } | null>(null)
const ask = ref<{ x: number; y: number } | null>(null)
const highlight = ref<{ page: number; box: number[] } | null>(null)
const qa = ref<{ open: (mode?: "selection" | "fulltext") => void }>()
let task: PDFDocumentLoadingTask | undefined,
  clearHighlight: number | undefined,
  disposed = false
function sheet(n: number) {
  return stack.value?.children[n - 1] as HTMLElement | undefined
}
function track() {
  const box = host.value
  if (!box || !pdf.value || !stack.value) return
  // 以阅读区上方三分之一处为准，滚动时仅查找当前页。
  let lo = 1,
    hi = pdf.value.numPages
  const y =
    box.scrollTop +
    Math.min(box.clientHeight / 3, (sheet(1)?.offsetHeight || 600) / 2)
  while (lo < hi) {
    const mid = Math.ceil((lo + hi) / 2)
    if ((sheet(mid)?.offsetTop ?? Infinity) <= y) lo = mid
    else hi = mid - 1
  }
  if (page.value !== lo) {
    page.value = lo
    draft.value = String(lo)
  }
}
function jump(n: number, box?: number[] | null) {
  const target = sheet(n)
  if (host.value && target && Number.isInteger(n)) {
    const mark = validBox(box)
    if (mark) {
      // 证据回到原页时滚动到段落附近，并短暂标出解析坐标。
      const top = (mark[1] / 1000) * target.offsetHeight
      host.value.scrollTop =
        target.offsetTop + top - Math.min(host.value.clientHeight / 3, 220)
      highlight.value = { page: n, box: mark }
      window.clearTimeout(clearHighlight)
      clearHighlight = window.setTimeout(() => (highlight.value = null), 8000)
    } else {
      host.value.scrollTop = target.offsetTop - 24
      highlight.value = null
    }
    page.value = n
  }
  draft.value = String(page.value)
}
function onSelection() {
  const selected = window.getSelection()
  if (!selected || selected.isCollapsed || !selected.rangeCount) {
    ask.value = null
    return
  }
  const anchor = selected.anchorNode
  const element =
    anchor?.nodeType === 1
      ? (anchor as Element)
      : (anchor?.parentElement ?? null)
  if (!element || !host.value?.contains(element)) {
    ask.value = null
    return
  }
  const text = selected.toString().trim()
  if (text.length < 2) {
    ask.value = null
    return
  }
  const sheetEl = element.closest(".sheet") as HTMLElement | null
  const number = Number(sheetEl?.dataset.page || "")
  selection.value = {
    text,
    page_no: Number.isInteger(number) && number > 0 ? number : null,
  }
  const rect = selected.getRangeAt(0).getBoundingClientRect()
  const x = Math.min(
    Math.max(10, rect.left + rect.width / 2 - 76),
    Math.max(10, window.innerWidth - 170),
  )
  ask.value = {
    x,
    y: Math.max(8, Math.min(rect.bottom + 8, window.innerHeight - 48)),
  }
}
function onScroll() {
  track()
  ask.value = null
}
function openQA(mode: "selection" | "fulltext" = "fulltext") {
  ask.value = null
  qa.value?.open(mode)
}
function submitPage() {
  const n = Number(draft.value.trim())
  jump(/^\d+$/.test(draft.value.trim()) ? n : page.value)
}
async function fit(delta = 0) {
  const box = host.value
  if (!box) return
  const current = page.value
  const before = sheet(current)
  const fraction = before
    ? (box.scrollTop + 24 - before.offsetTop) / before.offsetHeight
    : 0
  scale.value = Math.round((scale.value + delta) * 10) / 10
  width.value = Math.max(1, Math.min(820, box.clientWidth - 36)) * scale.value
  await nextTick()
  const after = sheet(current)
  if (after)
    box.scrollTop = after.offsetTop - 24 + fraction * after.offsetHeight
}
const resize = new ResizeObserver(() => void fit())
onMounted(async () => {
  if (sample) return
  try {
    const file = db.demo
      ? db.files.get(props.version)!
      : (
          await api.get<Blob>("/versions/" + props.version + "/file", {
            responseType: "blob",
          })
        ).data
    if (disposed) return
    url.value = URL.createObjectURL(file)
    const [engine, worker, data] = await Promise.all([
      import("pdfjs-dist"),
      import("pdfjs-dist/build/pdf.worker.min.mjs?url"),
      file.arrayBuffer(),
    ])
    if (disposed) return
    engine.GlobalWorkerOptions.workerSrc = worker.default
    textLayer.value = engine.TextLayer
    task = engine.getDocument({
      data,
      cMapUrl: "/pdf-assets/cmaps/",
      cMapPacked: true,
      standardFontDataUrl: "/pdf-assets/standard_fonts/",
      wasmUrl: "/pdf-assets/wasm/",
    })
    pdf.value = await task.promise
    const first = await pdf.value.getPage(1)
    if (disposed || !host.value) return
    const view = first.getViewport({ scale: 1 })
    ratio.value = view.height / view.width
    status.value = ""
    document.addEventListener("selectionchange", onSelection)
    await fit()
    if (props.initialPage) jump(props.initialPage, props.initialBox)
    if (host.value) resize.observe(host.value)
  } catch {
    status.value = "暂时无法显示该文档，请检查 PDF 文件或下载原件。"
  }
})
onBeforeUnmount(() => {
  disposed = true
  document.removeEventListener("selectionchange", onSelection)
  window.clearTimeout(clearHighlight)
  resize.disconnect()
  void task?.destroy()
  if (url.value) URL.revokeObjectURL(url.value)
})
</script>
<template>
  <section class="reader" role="dialog" aria-label="原文阅读">
    <header>
      <button class="reader-back" aria-label="返回，关闭阅读" @click="$emit('close')">
        <ArrowLeft :size="20" />返回
      </button>
      <strong class="truncate flex-1">{{ paper.title }}</strong>
      <template v-if="pdf">
        <ParsePanel
          v-if="!db.demo"
          :key="version"
          :version="version"
          :refresh="parseTick"
          @ready="parsed = true" />
        <IndexPanel v-if="!db.demo" :version="version" @parse="parseTick++" />
        <SummaryPanel
          v-if="!db.demo"
          :key="version + 'summary'"
          :version="version"
          @jump="jump"
          @parse="parseTick++"
        />
        <QaPanel
          v-if="!db.demo"
          ref="qa"
          :key="version + 'qa'"
            :paper-title="paper.title"
          :version="version"
          :selection="selection"
          @jump="jump"
        />
        <Translation
          v-if="parsed"
          :key="version + 'translation'"
          :version="version"
          :page-count="pdf.numPages"
          @jump="jump" />
        <div class="controls">
          <button
            class="icon"
            aria-label="上一页"
            :disabled="page === 1"
            @click="jump(page - 1)"
          >
            <ChevronLeft />
          </button>
          <form @submit.prevent="submitPage">
            <input
              v-model="draft"
              aria-label="页码"
              inputmode="numeric"
              autocomplete="off"
              @focus="($event.target as HTMLInputElement).select()"
              @blur="draft = String(page)"
              @keydown.esc="draft = String(page)"
            />
            <span>/ {{ pdf.numPages }}</span>
          </form>
          <button
            class="icon"
            aria-label="下一页"
            :disabled="page === pdf.numPages"
            @click="jump(page + 1)"
          >
            <ChevronRight />
          </button>
          <button
            class="icon"
            aria-label="缩小"
            :disabled="scale <= 0.6"
            @click="fit(-0.2)"
          >
            <Minus /></button
          >{{ Math.round(scale * 100) }}%
          <button
            class="icon"
            aria-label="放大"
            :disabled="scale >= 2"
            @click="fit(0.2)"
          >
            <Plus />
          </button></div
      ></template>
      <a
        v-if="url"
        :href="url"
        :download="paper.title + '.pdf'"
        aria-label="下载原文"
        ><Download
      /></a>
    </header>
    <button
      v-if="ask && !db.demo"
      type="button"
      class="ask-selection"
      :style="{ left: ask.x + 'px', top: ask.y + 'px' }"
      @mousedown.prevent
      @click="openQA('selection')"
    >
      就所选内容提问
    </button>
    <div
      ref="host"
      class="viewer min-w-0 min-h-0"
      @scroll.passive="onScroll"
    >
      <p v-if="status">{{ status }}</p>
      <Sample v-if="sample" :paper="paper" />
      <div
        v-else-if="pdf && host && width"
        ref="stack"
        :style="{ width: width + 'px' }"
        class="sheets"
      >
        <PdfSheet
          v-for="n in pdf.numPages"
          :key="n"
          :pdf="pdf"
          :number="n"
          :root="host"
          :width="width"
          :ratio="ratio"
          :highlight="highlight && highlight.page === n ? highlight.box : null"
          :text-layer="textLayer"
        />
      </div>
    </div>
  </section>
</template>
<style scoped>
.reader-back {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  gap: 6px;
  min-height: 44px;
  padding: 0 14px;
  border-radius: 9px;
  background: var(--pine);
  color: white;
  font-size: 15px;
  font-weight: 600;
}
.reader-back:hover {
  background: #0c5149;
}
.viewer {
  position: relative;
  scrollbar-gutter: stable;
}
.ask-selection {
  position: fixed;
  z-index: 5;
  padding: 6px 12px;
  border-radius: 999px;
  background: #12665c;
  color: white;
  font-size: 13px;
  font-weight: 600;
  white-space: nowrap;
  box-shadow: 0 4px 16px #123f3c40;
}
.ask-selection:hover {
  background: #0a5146;
}
.sheets {
  margin: auto;
  display: grid;
  gap: 18px;
}
.controls,
form {
  display: flex;
  align-items: center;
  gap: 6px;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
form input {
  width: 4.6ch;
  min-width: 44px;
  padding: 4px 2px;
  text-align: center;
  border: 1px solid #bdd1cc;
  border-radius: 6px;
  background: #f7faf9;
}
form input:focus {
  outline: 2px solid #167965;
}
@media (max-width: 1080px) {
  .reader header {
    flex-wrap: wrap;
    height: auto;
    padding: 6px 10px;
    gap: 4px;
  }
  .reader header strong {
    min-width: 0;
    font-size: 13px;
  }
  .controls {
    order: 5;
    width: 100%;
    justify-content: center;
    gap: 3px;
    font-size: 13px;
  }
  .controls .icon {
    width: 30px;
    height: 30px;
    padding: 4px;
  }
}
</style>
