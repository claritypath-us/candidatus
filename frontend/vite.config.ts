import { svelte } from '@sveltejs/vite-plugin-svelte';
import tailwindcss from '@tailwindcss/vite';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

/** The API in development: `uv run candidatus serve`, port from config/local.yml. */
const API = process.env.CANDIDATUS_API ?? 'http://127.0.0.1:8021';

/**
 * The same rules as the headers in backend/src/candidatus/main.py, for hosts that cannot send
 * headers, such as GitHub Pages. Only in the built pages, because Vite needs more in development.
 */
const RULES =
  "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'";
const safety: Plugin = {
  name: 'content-security-policy',
  apply: 'build',
  transformIndexHtml: () => [
    { tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: RULES }, injectTo: 'head-prepend' },
    { tag: 'meta', attrs: { name: 'referrer', content: 'no-referrer' }, injectTo: 'head-prepend' },
  ],
};

export default defineConfig({
  // Must match server.base_path in config/*.yml.
  base: '/candidatus/',
  plugins: [tailwindcss(), svelte(), safety],
  server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy: { '/candidatus/api': API } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
