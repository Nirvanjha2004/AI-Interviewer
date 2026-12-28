import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
  build: {
    rollupOptions: {
      output: {
        // React and the router change rarely: their own file stays cached between deploys.
        manualChunks(id) {
          if (/node_modules[\\/](react|react-dom|react-router|scheduler)[\\/]/.test(id)) return "vendor";
        },
      },
    },
  },
  server: {
    port: 3000,
  },
  test: {
    environment: "node",
  },
});
