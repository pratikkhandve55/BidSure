import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": process.env.BIDSURE_API_PROXY || "http://127.0.0.1:8000" },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return;
          if (/recharts|d3-|victory-vendor|lodash/.test(id)) return "charts";
          if (/react-dom|react-router|node_modules\/react\//.test(id))
            return "react";
          if (id.includes("zod")) return "validation";
        },
      },
    },
  },
});
