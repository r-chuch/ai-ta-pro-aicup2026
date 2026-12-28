/// <reference types="vitest/config" />
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// 後端預設 http://127.0.0.1:8765（configs/default.yaml 的 api.port）；可用 AI_TA_API 覆寫
const api = process.env.AI_TA_API ?? "http://127.0.0.1:8765";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": { target: api, changeOrigin: false } },
  },
  // 本機單人使用：主程式約 580 KB（gzip 185 KB），主要是 React 與 Markdown 解析；其他頁面已延遲載入
  build: { outDir: "dist", sourcemap: true, chunkSizeWarningLimit: 650 },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
