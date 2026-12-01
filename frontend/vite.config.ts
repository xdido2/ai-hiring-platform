import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// The API runs on the host-mapped port of the backend compose stack (58000).
// Everything is proxied so the SPA is same-origin in dev, as it is behind nginx.
const api = process.env.API_ORIGIN ?? "http://localhost:58000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) },
  },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": api,
      "/candidate": api,
      "/health": api,
      "/ws": { target: api.replace(/^http/, "ws"), ws: true },
      // Presigned storage URLs, same-origin (see src/lib/storage-url.ts).
      "/storage": { target: process.env.STORAGE_ORIGIN ?? "http://localhost:59000", changeOrigin: true, rewrite: (p) => p.replace(/^\/storage/, "") },
    },
  },
  build: {
    target: "es2023",
    chunkSizeWarningLimit: 1200,
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});
