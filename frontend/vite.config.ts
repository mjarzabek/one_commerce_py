import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import path from "node:path"
import { defineConfig } from "vite"

// W dev frontend działa na :5173, a zapytania /api i /admin przekazuje do Django na :8000.
// Dzięki temu przeglądarka widzi jedną domenę: ciasteczka sesji i CSRF działają bez CORS.
export default defineConfig({
  plugins: [tailwindcss(), react()],
  resolve: {
    alias: {
      "@": path.resolve(import.meta.dirname, "src"),
    },
  },
  server: {
    port: 5173,
    proxy: {
      "/api": "http://localhost:8000",
      "/admin": "http://localhost:8000",
      "/static": "http://localhost:8000",
      "/media": "http://localhost:8000",
    },
  },
})
