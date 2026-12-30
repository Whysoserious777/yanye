<script setup lang="ts">
import { vFormula, vMeasure } from "./formula";
import type { Part } from "./markup";

defineProps<{ parts: Part[] }>();
</script>
<template>
  <template v-for="(part, i) in parts" :key="i">
    <span
      v-if="part.math"
      v-measure
      v-formula="part"
      class="formula"
      :class="{ blockmath: part.display }"
    ></span>
    <component v-else-if="part.children" :is="part.tag"
      ><MarkupParts :parts="part.children"
    /></component>
    <component v-else :is="part.tag">{{ part.text }}</component>
  </template>
</template>
<style scoped>
.formula {
  display: inline-block;
  max-width: 100%;
  overflow: visible;
  vertical-align: baseline;
  line-height: 1.5;
}
.formula :deep(.katex) {
  display: inline-block;
  width: max-content;
  white-space: nowrap;
  overflow: visible;
}
.blockmath {
  display: block;
  text-align: center;
}
sup,
sub {
  font-size: 0.72em;
  line-height: 0;
}
</style>
