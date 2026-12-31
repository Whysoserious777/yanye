<script setup lang="ts">
import TranslatedText from "./TranslatedText.vue";
import { computed } from "vue";
import { citeSegments } from "./reading";

const props = defineProps<{ text: string; refs: number[] }>();
const emit = defineEmits<{ cite: [number] }>();
const parts = computed(() => citeSegments(props.text, props.refs));
</script>
<template>
  <span class="cited"
    ><template v-for="(part, i) in parts" :key="i"
      ><button
        v-if="part.ref"
        type="button"
        class="cite"
        :aria-label="'查看证据 ' + part.ref"
        @click="emit('cite', part.ref)"
      >
        [{{ part.ref }}]</button
      ><TranslatedText v-else :text="part.text" /></template
  ></span>
</template>
<style scoped>
.cited {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
.cite {
  display: inline;
  vertical-align: super;
  line-height: 1;
  margin: 0 1px;
  padding: 1px 3px;
  border-radius: 4px;
  background: #e0f1ec;
  color: #0b5d50;
  font-size: 0.78em;
  font-variant-numeric: tabular-nums;
}
.cite:hover {
  background: #c4e5dc;
}
</style>
