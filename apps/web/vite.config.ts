import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        manualChunks: { markdown: ["react-markdown", "remark-gfm"] },
      },
    },
  },
  server: {
    host: "127.0.0.1",
    port: 5174,
    proxy: { "/api": `http://127.0.0.1:${process.env.PAO_PORT || "8876"}` },
  },
});
