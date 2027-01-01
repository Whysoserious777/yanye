<script setup lang="ts">
import katex from "katex"
import "katex/dist/katex.min.css"
import { ref, watch, onBeforeUnmount } from "vue"
import { api } from "../app/data"
import { parts, numbered, type Chapter } from "./documentBlocks"
const props = defineProps<{
  block: Chapter
  papers: string[]
  numbers: string[]
}>()
const urls = ref<Record<string, string>>({})
let closed = false
watch(
  () => props.block,
  async (b) => {
    for (const n of parts(b)) {
      if (n.kind !== "figure" || !n.material || urls.value[n.material]) continue
      try {
        const data = (
          await api.get("/materials/" + n.material + "/file", {
            responseType: "blob",
          })
        ).data
        if (!closed && !urls.value[n.material])
          urls.value[n.material] = URL.createObjectURL(data)
      } catch {
        /* 保留图注，提示原图不可用 */
      }
    }
  },
  { immediate: true },
)
onBeforeUnmount(() => {
  closed = true
  Object.values(urls.value).forEach((u) => URL.revokeObjectURL(u))
})
</script>
<template>
  <section class="reading">
    <template v-for="(n, i) in parts(block)" :key="i">
      <p v-if="n.kind === 'paragraph'">
        {{ numbered(n.text, block.sources ?? papers, numbers) }}
      </p>
      <h3 v-else-if="n.kind === 'h2'">{{ n.text }}</h3>
      <h4 v-else-if="n.kind === 'h3'">{{ n.text }}</h4>
      <figure v-else-if="n.kind === 'figure'">
        <img
          v-if="n.material && urls[n.material]"
          :src="urls[n.material]"
          :alt="n.text"
        /><span v-else>原图暂不可用</span>
        <figcaption>{{ n.text }}</figcaption>
      </figure>
      <div v-else-if="n.kind === 'table'" class="wide">
        <table>
          <tbody>
            <tr v-for="(r, j) in n.rows" :key="j">
              <td v-for="(cell, k) in r" :key="k">{{ cell }}</td>
            </tr>
          </tbody>
        </table>
      </div>
      <div
        v-else
        class="wide"
        v-html="
          katex.renderToString(n.text, {
            displayMode: true,
            throwOnError: false,
            trust: false,
          })
        "
      ></div>
    </template>
  </section>
</template>
<style scoped>
.reading {
  overflow-wrap: anywhere;
  line-height: 1.95;
  color: #243345;
  min-width: 0;
}
p {
  white-space: pre-wrap;
}
figure {
  text-align: center;
  margin: 1rem 0;
}
img {
  max-width: 100%;
  max-height: 440px;
}
.wide {
  overflow: auto;
}
table {
  border-collapse: collapse;
  width: 100%;
}
td {
  padding: 7px;
  border: 1px solid #d1dce5;
}
tr:first-child {
  background: #eff6f6;
}
</style>
