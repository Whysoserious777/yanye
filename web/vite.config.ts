import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"
import tailwind from "@tailwindcss/vite"
import { cpSync } from "node:fs"

// 中文映射表及字体随应用本地提供，阅读时无需访问外网。
for (const dir of ["cmaps", "standard_fonts", "wasm"]) {
  cpSync("node_modules/pdfjs-dist/" + dir, "public/pdf-assets/" + dir, {
    recursive: true,
  })
}

const proxy = { "/api": process.env.API_TARGET || "http://127.0.0.1:8000" }

export default defineConfig({
  plugins: [vue(), tailwind()],
  server: {
    proxy,
    // Windows 下编辑工具的临时目录被占用时会被文件监听器误判为源码变更，
    // 忽略这些临时产物，避免开发服务因 EBUSY 崩溃。
    watch: {
      ignored: [
        "**/.git/**",
        "**/node_modules/**",
        "**/*.tmpdir/**",
        "**/*.tmp",
      ],
    },
  },
  preview: { proxy },
  build: { target: "es2022", emptyOutDir: false },
})
