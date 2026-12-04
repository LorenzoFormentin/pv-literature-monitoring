import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Avoids a dependency on @types/node for one variable.
declare const process: { env: Record<string, string | undefined> };

// The browser talks only to this server; /api goes on to the backend (same origin for the cookie).
const proxy = {
  "/api": {
    target: process.env.API_PROXY_TARGET ?? "http://localhost:8000",
    rewrite: (path: string) => path.replace(/^\/api/, ""),
  },
};

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  preview: { proxy },
});
