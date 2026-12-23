import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The API runs locally on 8010; the dev server proxies /api so there is no CORS setup.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8010" },
  },
});
