import { createApp, h } from "vue"
import { createPinia } from "pinia"
import { RouterView, createRouter, createWebHistory } from "vue-router"
import Library from "./features/Library.vue"
import Auth from "./features/Auth.vue"
import "element-plus/es/components/dialog/style/css"
import "element-plus/es/components/message/style/css"
import "element-plus/es/components/message-box/style/css"
import "./style.css"

const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: "/",
      redirect: () =>
        sessionStorage.getItem("session") ? "/library" : "/login",
    },
    { path: "/login", component: Auth },
    { path: "/register", component: Auth },
    { path: "/demo", component: Library },
    { path: "/demo/search", component: Library },
    { path: "/demo/settings", component: Library },
    { path: "/search", component: Library },
    { path: "/settings", component: Library },
    { path: "/tasks", component: Library },
    { path: "/library", component: Library },
    { path: "/projects/:id", component: Library },
    { path: "/projects/:id/compare", component: Library },
    { path: "/projects/:id/writing", component: Library },
    { path: "/projects/:id/ideas", component: Library },
    { path: "/:pathMatch(.*)*", redirect: "/" },
  ],
})
router.beforeEach((to) => {
  if (
    (["/library", "/search", "/settings", "/tasks"].includes(to.path) ||
      to.path.startsWith("/projects/")) &&
    !sessionStorage.getItem("session")
  )
    return "/login"
  if (
    ["/login", "/register"].includes(to.path) &&
    sessionStorage.getItem("session")
  )
    return "/library"
})
createApp({
  render: () =>
    h(RouterView, {
      key: router.currentRoute.value.path.startsWith("/demo") ? "demo" : "live",
    }),
})
  .use(createPinia())
  .use(router)
  .mount("#app")
