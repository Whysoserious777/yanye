<script setup lang="ts">
import TranslatedText from "./TranslatedText.vue";
import { MapPin } from "lucide-vue-next";
import type { Evidence } from "./reading";

defineProps<{ evidence: Evidence[] }>();
const emit = defineEmits<{ jump: [page: number, box: number[] | null] }>();
</script>
<template>
  <ul class="evidence">
    <li v-for="item in evidence" :key="item.id">
      <button
        type="button"
        class="card"
        :disabled="!item.page_no"
        :aria-label="
          item.page_no ? '回到原文第 ' + item.page_no + ' 页' : '无法定位到原页'
        "
        @click="emit('jump', item.page_no as number, item.bbox)"
      >
        <span class="head">
          <b>[{{ item.ref }}]</b><MapPin :size="14" />
          <span v-if="item.page_no">原文第 {{ item.page_no }} 页</span>
          <span v-else>原文缺少页码，无法定位</span>
          <span v-if="item.paragraph_ordinal">
            · 段落 {{ item.paragraph_ordinal }}</span
          >
        </span>
        <span v-if="item.section" class="section">{{ item.section }}</span>
        <span class="quote">“<TranslatedText :text="item.quote" />”</span>
      </button>
    </li>
  </ul>
</template>
<style scoped>
.evidence {
  display: grid;
  gap: 8px;
  margin-top: 8px;
  text-align: left;
}
.card {
  display: grid;
  gap: 4px;
  width: 100%;
  padding: 10px 12px;
  border: 1px solid #d8e5e1;
  border-radius: 9px;
  background: #f8fbfa;
  text-align: left;
}
.card:enabled:hover {
  border-color: #52a08f;
  background: #f1f9f6;
}
.head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px;
  color: #0e6b5b;
  font-size: 12px;
  font-weight: 600;
}
.head b {
  font-variant-numeric: tabular-nums;
}
.section {
  color: #68807a;
  font-size: 12px;
  overflow-wrap: anywhere;
}
.quote {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  color: #34484d;
  font-size: 13px;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
.card:disabled .head {
  color: #8a6a3c;
}
</style>
