import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Vite config for the chat SPA. The dev server listens on all interfaces so it
// works inside the Docker network as well as on localhost.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "0.0.0.0",
    port: 5173,
  },
  preview: {
    host: "0.0.0.0",
    port: 5173,
  },
});
