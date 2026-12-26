import { svelte } from '@sveltejs/vite-plugin-svelte';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'vitest/config';

/** The API in development: `uv run candidatus serve`, port from config/local.yml. */
const API = process.env.CANDIDATUS_API ?? 'http://127.0.0.1:8021';

export default defineConfig({
  // Must match server.base_path in config/*.yml.
  base: '/candidatus/',
  plugins: [tailwindcss(), svelte()],
  server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy: { '/candidatus/api': API } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
