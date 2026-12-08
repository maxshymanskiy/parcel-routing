import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const api = process.env.CABINET_API_ORIGIN ?? "http://127.0.0.1:8000";

export default defineConfig({
  base: "/cabinet/",
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": api, "/assets": api, "/docs": api },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
