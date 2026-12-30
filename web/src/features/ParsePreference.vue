<script setup lang="ts">
import { ref, onMounted } from "vue"
import { api, errorText } from "../app/data"
const remembered = ref(false),
  error = ref("")
async function refresh(revoke = false) {
  try {
    const { data } = revoke
      ? await api.post("/me/mineru/revoke")
      : await api.get("/me/mineru")
    remembered.value = data.remembered
    error.value = ""
  } catch (e) {
    error.value = errorText(e)
  }
}
onMounted(() => refresh())
</script>
<template>
  <div class="pref" v-if="error || remembered">
    <span v-if="error">{{ error }}</span>
    <span v-else
      >已允许论文解析时将完整 PDF 发送至
      MinerU。撤销后，已发送的文件无法收回。</span
    >
    <button @click="refresh(true)">撤销 MinerU 授权</button>
  </div>
</template>
<style scoped>
.pref {
  display: flex;
  align-items: center;
  gap: 12px;
  flex-wrap: wrap;
  color: #45645e;
  font-size: 13px;
  margin: 12px 0;
}
.pref button {
  color: #9c4629;
}
</style>
