import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// In sviluppo il frontend gira su :5173 e inoltra /api al backend su :8000 (anche il WebSocket).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://localhost:8000", ws: true } },
  },
});
