import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, ".", ["API_PROXY_TARGET", "DEV_USE_POLLING"]);
  return {
    plugins: [react()],
    server: {
      proxy: {
        "/api": {
          target: env.API_PROXY_TARGET || "http://127.0.0.1:8091",
          changeOrigin: false,
        },
      },
      watch: { usePolling: env.DEV_USE_POLLING === "true" },
    },
  };
});
