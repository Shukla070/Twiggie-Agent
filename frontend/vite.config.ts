import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // The page and the API share one address, so the login cookie works without extra rules.
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/mcp": "http://127.0.0.1:8000" } },
});
