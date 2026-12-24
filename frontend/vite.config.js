import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  // Local font files are ~300 small WOFF2 files; keep them as real files (not inlined).
  build: {
    assetsInlineLimit: 1024,
    rollupOptions: {
      input: {
        main: 'index.html',
        export: 'export.html',
      },
    },
  },
  server: {
    port: 5174,
    proxy: {
      '/api': {
        target: process.env.CAPARY_API_TARGET || 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
  },
});
