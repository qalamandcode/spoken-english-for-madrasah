import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built into the server's static folder. Target Chrome 109: the last version on Windows 7.
export default defineConfig({
  plugins: [react()],
  build: {
    target: "chrome109",
    cssTarget: "chrome109",
    outDir: "../server/englishlab/static",
    emptyOutDir: true,
  },
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/fonts": "http://127.0.0.1:8000" } },
});
