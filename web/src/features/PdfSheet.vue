<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount, watch } from "vue"
import type { PDFDocumentProxy } from "pdfjs-dist"
const props = defineProps<{
  pdf: PDFDocumentProxy
  number: number
  root: HTMLElement
  width: number
  ratio: number
  highlight?: number[] | null
  /** 由阅读器动态导入后传入，避免静态引入 pdf.js 增大首屏包。 */
  textLayer?: typeof import("pdfjs-dist").TextLayer | null
}>()
const holder = ref<HTMLElement>(),
  textHost = ref<HTMLElement>(),
  visible = ref(false),
  ratio = ref(props.ratio),
  failed = ref(false)
const observer = new IntersectionObserver(
  ([entry]) => {
    visible.value = entry.isIntersecting
  },
  { root: props.root, rootMargin: "75% 0px" },
)
onMounted(() => observer.observe(holder.value!))
onBeforeUnmount(() => observer.disconnect())
// 保留页高，离开预加载区时释放画布。缩放时先保留上一帧。
watch(
  [visible, () => props.width],
  async ([show, width], _, cleanup) => {
    const el = holder.value
    const text = textHost.value
    if (!el || !text) return
    if (!show) {
      el.replaceChildren()
      text.replaceChildren()
      return
    }
    let cancelled = false
    let cancel: (() => void) | undefined
    let cancelText: (() => void) | undefined
    cleanup(() => {
      cancelled = true
      cancel?.()
      cancelText?.()
    })
    failed.value = false
    try {
      const sheet = await props.pdf.getPage(props.number)
      if (cancelled) return
      const base = sheet.getViewport({ scale: 1 })
      ratio.value = base.height / base.width
      const css = sheet.getViewport({ scale: width / base.width })
      const viewport = sheet.getViewport({
        scale: (width / base.width) * Math.min(devicePixelRatio, 2),
      })
      const canvas = document.createElement("canvas")
      canvas.width = viewport.width
      canvas.height = viewport.height
      canvas.style.width = "100%"
      canvas.style.height = "100%"
      const draw = sheet.render({ canvas, viewport })
      cancel = () => draw.cancel()
      // 文字层用于选段与问答；渲染失败不影响画布阅读。
      text.replaceChildren()
      text.style.setProperty("--total-scale-factor", String(css.scale))
      text.style.setProperty("--scale-round-x", "1px")
      text.style.setProperty("--scale-round-y", "1px")
      const Layer = props.textLayer
      let rendered: PromiseSettledResult<unknown> = { status: "fulfilled", value: null }
      if (Layer) {
        const layer = new Layer({
          textContentSource: sheet.streamTextContent(),
          container: text,
          viewport: css,
        })
        cancelText = () => layer.cancel()
        ;[rendered] = await Promise.allSettled([draw.promise, layer.render()])
      } else {
        await draw.promise
      }
      if (cancelled) return
      if (rendered.status === "rejected") {
        failed.value = true
        return
      }
      el.replaceChildren(canvas)
    } catch {
      if (!cancelled) failed.value = true
    }
  },
  { flush: "post" },
)
</script>
<template>
  <div
    class="sheet"
    :data-page="number"
    :aria-label="'第 ' + number + ' 页'"
    :style="{
      height: width * ratio + 'px',
      marginBottom:
        number === pdf.numPages
          ? 'max(0px, calc(100dvh - ' + (width * ratio + 100) + 'px))'
          : undefined,
    }"
  >
    <div ref="holder" class="surface"></div>
    <div ref="textHost" class="textLayer"></div>
    <div
      v-if="highlight && highlight.length === 4"
      class="evidence-highlight"
      :style="{
        left: highlight[0] / 10 + '%',
        top: highlight[1] / 10 + '%',
        width: (highlight[2] - highlight[0]) / 10 + '%',
        height: (highlight[3] - highlight[1]) / 10 + '%',
      }"
    ></div>
    <p v-if="failed" role="alert">
      第 {{ number }} 页加载失败，请下载原件查看。
    </p>
  </div>
</template>
<style scoped>
.sheet {
  position: relative;
  background: white;
  box-shadow: 0 2px 10px #193a4b19;
}
.surface {
  position: absolute;
  inset: 0;
}
/* 与 pdf.js viewer 的文字层规则一致，动态生成的 span 需用 :deep 命中。 */
:deep(.textLayer) {
  position: absolute;
  inset: 0;
  z-index: 2;
  overflow: clip;
  line-height: 1;
  text-align: initial;
  text-size-adjust: none;
  forced-color-adjust: none;
  transform-origin: 0 0;
  caret-color: CanvasText;
  --min-font-size: 1;
  --text-scale-factor: calc(var(--total-scale-factor) * var(--min-font-size));
  --min-font-size-inv: calc(1 / var(--min-font-size));
}
:deep(.textLayer :is(span, br)) {
  position: absolute;
  color: transparent;
  white-space: pre;
  cursor: text;
  transform-origin: 0% 0%;
}
:deep(.textLayer > :not(.markedContent)),
:deep(.textLayer .markedContent span:not(.markedContent)) {
  z-index: 1;
  --font-height: 0;
  font-size: calc(var(--text-scale-factor) * var(--font-height));
  --scale-x: 1;
  --rotate: 0deg;
  transform: rotate(var(--rotate)) scaleX(var(--scale-x))
    scale(var(--min-font-size-inv));
}
:deep(.textLayer .markedContent) {
  display: contents;
}
:deep(.textLayer span[role="img"]) {
  user-select: none;
  cursor: default;
}
:deep(.textLayer ::selection) {
  background: rgba(0, 90, 200, 0.25);
}
.evidence-highlight {
  position: absolute;
  z-index: 3;
  pointer-events: none;
  border: 2px solid rgba(204, 126, 0, 0.8);
  border-radius: 3px;
  background: rgba(255, 196, 60, 0.28);
  box-shadow: 0 0 0 3px rgba(255, 200, 60, 0.18);
}
.sheet p {
  position: relative;
  padding: 20px;
}
</style>
