<script setup lang="ts">
import { computed } from "vue";
import MarkupParts from "./MarkupParts.vue";
import { parseMarkup } from "./markup";
import "katex/dist/katex.min.css";

const props = defineProps<{ text: string }>();
// 只接受固定的行内格式，未知标记始终作为纯文本显示。
const tokens = computed(() => parseMarkup(props.text));
</script>
<template>
  <MarkupParts :parts="tokens" />
</template>
