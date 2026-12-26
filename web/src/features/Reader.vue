<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, shallowRef } from "vue"
import {
  ChevronLeft,
  ChevronRight,
  Minus,
  Plus,
  X,
  Download,
} from "lucide-vue-next"
import { api, useLibrary, errorText, type Paper } from "../app/data"
import Sample from "../shared/Sample.vue"
import type {
  PDFDocumentLoadingTask,
  PDFDocumentProxy,
  RenderTask,
} from "pdfjs-dist"
const props = defineProps<{ paper: Paper; version: string }>()
defineEmits<{ close: [] }>()
const db = useLibrary()
const sample = db.demo && !db.files.has(props.version)
const pdf = shallowRef<PDFDocumentProxy>()
const page = ref(1),
  scale = ref(1),
  canvas = ref<HTMLCanvasElement>(),
  host = ref<HTMLDivElement>()
const status = ref(sample ? "" : "正在加载文档…"),
  url = ref("")
let task: PDFDocumentLoadingTask | undefined,
  draw: RenderTask | undefined,
  seq = 0,
  disposed = false
function changeView(pageDelta: number, zoomDelta: number) {
  page.value += pageDelta
  scale.value = Math.round((scale.value + zoomDelta) * 10) / 10
  void render()
}
async function render() {
  const id = ++seq
  draw?.cancel()
  if (!pdf.value || !host.value || !canvas.value) return
  try {
    const sheet = await pdf.value.getPage(page.value)
    if (id !== seq || !canvas.value) return
    const width = Math.min(820, host.value.clientWidth - 36) * scale.value
    const viewport = sheet.getViewport({
      scale:
        (width / sheet.getViewport({ scale: 1 }).width) *
        Math.min(devicePixelRatio, 2),
    })
    canvas.value.width = viewport.width
    canvas.value.height = viewport.height
    canvas.value.style.width = width + "px"
    draw = sheet.render({ canvas: canvas.value, viewport })
    await draw.promise
    host.value?.scrollTo(0, 0)
    status.value = ""
  } catch (error) {
    if (id === seq) status.value = errorText(error)
  }
}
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
    task = engine.getDocument({
      data,
      cMapUrl: "/pdf-assets/cmaps/",
      cMapPacked: true,
      standardFontDataUrl: "/pdf-assets/standard_fonts/",
      wasmUrl: "/pdf-assets/wasm/",
    })
    pdf.value = await task.promise
    await render()
    window.addEventListener("resize", render)
  } catch {
    status.value = "暂时无法显示该文档，请检查 PDF 文件或下载原件。"
  }
})
onBeforeUnmount(() => {
  disposed = true
  seq++
  window.removeEventListener("resize", render)
  draw?.cancel()
  void task?.destroy()
  if (url.value) URL.revokeObjectURL(url.value)
})
</script>
<template>
  <section class="reader" role="dialog" aria-label="原文阅读">
    <header>
      <button class="icon" aria-label="关闭阅读" @click="$emit('close')">
        <X />
      </button>
      <strong class="truncate flex-1">{{ paper.title }}</strong>
      <template v-if="pdf">
        <button
          class="icon"
          aria-label="上一页"
          :disabled="page === 1"
          @click="changeView(-1, 0)"
        >
          <ChevronLeft />
        </button>
        <span>{{ page }} / {{ pdf.numPages }}</span>
        <button
          class="icon"
          aria-label="下一页"
          :disabled="page === pdf.numPages"
          @click="changeView(1, 0)"
        >
          <ChevronRight />
        </button>
        <button
          class="icon"
          aria-label="缩小"
          :disabled="scale <= 0.6"
          @click="changeView(0, -0.2)"
        >
          <Minus /></button
        >{{ Math.round(scale * 100) }}%
        <button
          class="icon"
          aria-label="放大"
          :disabled="scale >= 2"
          @click="changeView(0, 0.2)"
        >
          <Plus />
        </button>
      </template>
      <a
        v-if="url"
        :href="url"
        :download="paper.title + '.pdf'"
        aria-label="下载原文"
        ><Download
      /></a>
    </header>
    <div ref="host" class="viewer">
      <p v-if="status">{{ status }}</p>
      <Sample v-if="sample" :paper="paper" /><canvas v-else ref="canvas" />
    </div>
  </section>
</template>
