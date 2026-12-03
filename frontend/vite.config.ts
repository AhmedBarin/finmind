/// <reference types="vitest/config" />
import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

const API = process.env.FINMIND_API ?? 'http://127.0.0.1:8000';

// The app is served by FastAPI under /app/ in production. In development the
// Vite server proxies API calls to the FastAPI dev server.
export default defineConfig({
  base: '/app/',
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { '/api': API, '/news': API, '/health': API },
  },
  build: { outDir: 'dist', sourcemap: true },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
  },
});
