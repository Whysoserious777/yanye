<script setup lang="ts">
import { computed, ref, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { ArrowRight, Eye, EyeOff } from "lucide-vue-next"
import { api, errorText } from "../app/data"
const route = useRoute(),
  router = useRouter()
const signUp = computed(() => route.path === "/register")
const name = ref(""),
  password = ref(""),
  confirm = ref(""),
  message = ref(""),
  busy = ref(false),
  show = ref(false)
watch(signUp, () => {
  message.value = password.value = confirm.value = ""
  show.value = false
})
async function submit() {
  if (busy.value) return
  const n = [...password.value].length
  if (signUp.value && (n < 15 || n > 64)) {
    message.value = "密码须为 15 至 64 个字符"
    return
  }
  if (signUp.value && password.value !== confirm.value) {
    message.value = "两次密码不一致"
    return
  }
  busy.value = true
  try {
    const { data } = await api.post(
      signUp.value ? "/auth/register" : "/auth/login",
      {
        username: name.value,
        password: password.value,
        confirm_password: signUp.value ? confirm.value : undefined,
      },
    )
    sessionStorage.setItem("session", data.access_token)
    await router.replace("/library")
  } catch (error) {
    message.value = errorText(error)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <div class="auth">
    <section class="poster">
      <div class="brand"><img src="/leaf.svg" alt="" />研页</div>
      <h1>让每篇论文，<br />回到它的研究脉络。</h1>
      <svg viewBox="0 0 600 320" aria-hidden="true">
        <path
          v-for="i in 40"
          :key="i"
          :d="`M20 ${40 + i * 3} Q180 ${-40 + i * 4} 300 ${180 + i * 3} Q420 ${-40 + i * 4} 580 ${40 + i * 3} L${520 + i} ${210 + i * 2} Q380 ${180 + i} 300 ${180 + i * 3} Q210 ${180 + i} ${80 - i} ${210 + i * 2}Z`"
          fill="none"
          stroke="currentColor"
          opacity=".48"
        />
      </svg>
    </section>
    <form @submit.prevent="submit">
      <div class="brand md:hidden"><img src="/leaf.svg" alt="" />研页</div>
      <h1>{{ signUp ? "创建账号" : "欢迎回来" }}</h1>
      <p>
        {{
          signUp
            ? "首版暂不支持找回密码，请妥善保存密码。"
            : "登录研页，继续阅读与整理文献。"
        }}
      </p>
      <label
        >用户名<input
          required
          v-model.trim="name"
          autocomplete="username"
          placeholder="输入用户名"
      /></label>
      <label
        >密码
        <div class="relative">
          <input
            required
            v-model="password"
            :autocomplete="signUp ? 'new-password' : 'current-password'"
            :type="show ? 'text' : 'password'"
            :placeholder="signUp ? '15 至 64 个字符' : '输入密码'"
          /><button
            type="button"
            class="absolute right-3 top-3"
            @click="show = !show"
            aria-label="切换密码显示"
          >
            <component :is="show ? EyeOff : Eye" />
          </button></div
      ></label>
      <label v-if="signUp"
        >确认密码<input
          required
          v-model="confirm"
          autocomplete="new-password"
          type="password"
      /></label>
      <p role="alert" v-if="message" class="error">{{ message }}</p>
      <button class="primary w-full" :disabled="busy">
        {{ signUp ? "注册并登录" : "登录" }}<ArrowRight />
      </button>
      <div class="flex justify-between">
        <RouterLink :to="signUp ? '/login' : '/register'">{{
          signUp ? "已有账号，去登录" : "注册新账号"
        }}</RouterLink
        ><RouterLink to="/demo">体验示例论文库</RouterLink>
      </div>
    </form>
  </div>
</template>
