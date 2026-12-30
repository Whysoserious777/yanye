<script setup lang="ts">
import { defineAsyncComponent, ref, onMounted, onBeforeUnmount } from "vue";
import { api } from "../app/data";
const TranslatedText = defineAsyncComponent(
  () => import("./TranslatedText.vue"),
);
type Cell = { text: string; header: boolean; colspan: number; rowspan: number };
const props = defineProps<{
  path: string;
  visual: {
    kind: string;
    index: number;
    box: number[] | null;
    legacy?: boolean;
    cells?: Cell[][];
    /** 旧解析表格的原始图注；新解析的图注作为译文段落展示。 */
    originalCaption?: string;
  };
}>();
const url = ref(""),
  failed = ref(false),
  loading = ref(false),
  host = ref<HTMLElement>();
let controller: AbortController | undefined;
function clear() {
  if (url.value) URL.revokeObjectURL(url.value);
  url.value = "";
}
function fail() {
  clear();
  failed.value = true;
}
async function load() {
  if (loading.value) return;
  loading.value = true;
  failed.value = false;
  controller?.abort();
  const request = new AbortController();
  controller = request;
  try {
    const { data } = await api.get<Blob>(
      props.path + "/visuals/" + props.visual.index,
      { responseType: "blob", signal: request.signal },
    );
    if (!request.signal.aborted) url.value = URL.createObjectURL(data);
  } catch {
    if (!request.signal.aborted) fail();
  } finally {
    if (controller === request) loading.value = false;
  }
}
const observer = new IntersectionObserver(
  ([entry]) => {
    if (!entry?.isIntersecting) return;
    observer.disconnect();
    void load();
  },
  { rootMargin: "700px" },
);
onMounted(() => {
  if (!props.visual.cells?.length) observer.observe(host.value!);
});
onBeforeUnmount(() => {
  observer.disconnect();
  controller?.abort();
  clear();
});
</script>
<template>
  <figure ref="host">
    <div v-if="visual.cells?.length" class="grid-wrap">
      <table aria-label="原文表格">
        <caption v-if="visual.legacy && visual.originalCaption">
          <TranslatedText :text="visual.originalCaption" />
        </caption>
        <tbody>
          <tr v-for="(row, i) in visual.cells" :key="i">
            <component
              v-for="(cell, j) in row"
              :key="j"
              :is="cell.header ? 'th' : 'td'"
              :colspan="cell.colspan"
              :rowspan="cell.rowspan"
              ><TranslatedText :text="cell.text"
            /></component>
          </tr>
        </tbody>
      </table>
    </div>
    <template v-else>
      <figcaption v-if="visual.kind === 'table'">原文表格（截图）</figcaption>
      <img
        v-if="url"
        :src="url"
        :alt="
          visual.kind === 'table'
            ? '原文表格'
            : visual.kind === 'references'
              ? '参考文献'
              : '原文插图'
        "
        @error="fail"
      />
      <span v-if="failed"
        >无法显示，请查看原文
        <button type="button" @click="load">重试</button></span
      >
      <span v-else-if="!url">正在读取原文图表…</span>
    </template>
  </figure>
</template>
<style scoped>
table {
  border-collapse: collapse;
  width: 100%;
  color: #203835;
}
.grid-wrap {
  overflow-x: auto;
}
th,
td {
  padding: 7px 10px;
  border: 1px solid #d6e4df;
  white-space: pre-line;
}
th,
tr:first-child {
  background: #edf6f3;
  font-weight: 600;
}
caption,
figcaption {
  margin-bottom: 6px;
}
figure {
  margin: 18px auto;
  min-height: 42px;
  text-align: center;
  color: #54776e;
  font-size: 14px;
}
img {
  max-width: 100%;
  height: auto;
  margin: auto;
  display: block;
}
</style>
