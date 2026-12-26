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
  server: { proxy },
  preview: { proxy },
  build: { target: "es2022", emptyOutDir: false },
})
