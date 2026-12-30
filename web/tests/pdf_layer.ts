// 仅用于开发环境的组件级验证：由 Vite 提供页面，不访问业务 API。
import { createApp, defineComponent, h, nextTick, onMounted, ref, shallowRef } from "vue"
import { getDocument, GlobalWorkerOptions } from "pdfjs-dist"
import worker from "pdfjs-dist/build/pdf.worker.min.mjs?url"
import PdfSheet from "../src/features/PdfSheet.vue"

GlobalWorkerOptions.workerSrc = worker

const app = createApp(
  defineComponent({
    setup() {
      const root = ref<HTMLElement>()
      const ready = ref(false)
      const pdf = shallowRef<any>()
      const textLayer = shallowRef<any>()
      const highlight = ref<number[] | null>(null)
      const width = 680
      const ratio = ref(1.414)
      onMounted(() => (ready.value = true))
      async function load(base64: string) {
        const binary = atob(base64)
        const bytes = Uint8Array.from(binary, (char) => char.charCodeAt(0))
        const document = await getDocument({ data: bytes }).promise
        const page = await document.getPage(1)
        const viewport = page.getViewport({ scale: 1 })
        ratio.value = viewport.height / viewport.width
        textLayer.value = (await import("pdfjs-dist")).TextLayer
        pdf.value = document
        await nextTick()
      }
      function setHighlight(box: number[] | null) {
        highlight.value = box
      }
      ;(window as any).pdfHarness = {
        load,
        setHighlight,
        pages: () => pdf.value?.numPages ?? 0,
      }
      return () =>
        h(
          "div",
          {
            style:
              "padding:20px;background:#e8edec;min-height:100vh;font-family:'Segoe UI',sans-serif",
          },
          [
            h(
              "div",
              {
                ref: root,
                class: "viewer",
                style:
                  "position:relative;overflow:auto;height:880px;width:720px;margin:auto;background:#e8edec;text-align:center",
              },
              [
                pdf.value && root.value && ready.value
                  ? h(
                      "div",
                      {
                        class: "sheets",
                        style:
                          "width:" +
                          width +
                          "px;margin:auto;display:grid;gap:18px;padding:18px 0",
                      },
                      [
                        h(PdfSheet, {
                          pdf: pdf.value,
                          number: 1,
                          root: root.value,
                          width,
                          ratio: ratio.value,
                          highlight: highlight.value,
                          textLayer: textLayer.value,
                        }),
                      ],
                    )
                  : null,
              ],
            ),
          ],
        )
    },
  }),
)
app.mount("#app")
