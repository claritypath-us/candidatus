import { readFileSync } from 'node:fs';
import { svelte } from '@sveltejs/vite-plugin-svelte';
import tailwindcss from '@tailwindcss/vite';
import { marked } from 'marked';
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

/** Fills privacy.html and terms.html from legal/*.md, so that the wording is in one place. */
const read = (name: string): string => readFileSync(new URL(`./legal/${name}`, import.meta.url), 'utf8');
const legal: Plugin = {
  name: 'legal-pages',
  transformIndexHtml: {
    order: 'pre',
    handler: (html) => html.replace(/<!-- legal\/(\w+\.md) -->/, (_, name: string) =>
      read('frame.html').replace('<!-- text -->', () => marked.parse(read(name), { async: false }))),
  },
};

export default defineConfig({
  // Must match server.base_path in config/*.yml.
  base: '/candidatus/',
  plugins: [tailwindcss(), svelte(), legal, safety],
  build: { rolldownOptions: { input: ['index.html', 'privacy.html', 'terms.html'] } },
  // The API refuses requests whose origin and host differ, so the host must stay as it is.
  server: { host: '127.0.0.1', port: 5174, strictPort: true, proxy: { '/candidatus/api': { target: API, changeOrigin: false } } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
});
