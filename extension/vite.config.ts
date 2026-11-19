/// <reference types="vitest" />
// Extension pages + service worker. The content script is a separate IIFE build
// (vite.content.config.ts) because content scripts cannot be ES modules.
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const DEFAULT_BACKEND = process.env.WEBAGENT_BACKEND ?? 'https://15-135-180-252.sslip.io'
const BENCH_ORIGINS: string[] = JSON.parse(readFileSync(resolve(__dirname, '../bench/origins.json'), 'utf8')).origins

// Writes dist*/manifest.json from public/manifest.json. Only `--mode bench` adds static host
// permissions for the bench origins; the production manifest has none (per-site user grants).
function manifest(mode: string, outDir: string): Plugin {
  return {
    name: 'webagent-manifest',
    apply: 'build',
    closeBundle() {
      const m = JSON.parse(readFileSync(resolve(__dirname, 'public/manifest.json'), 'utf8'))
      if (mode === 'bench') {
        // Bench/e2e: the bench sites plus the (usually local stub) backend need no user grant.
        const backend = new URL(DEFAULT_BACKEND).origin
        m.host_permissions = [...new Set([...BENCH_ORIGINS, backend])].map((o) => `${o}/*`)
      }
      writeFileSync(resolve(__dirname, outDir, 'manifest.json'), JSON.stringify(m, null, 2) + '\n')
    },
  }
}

export default defineConfig(({ mode }) => {
  const outDir = mode === 'bench' ? 'dist-bench' : 'dist'
  return {
    publicDir: false,
    plugins: [manifest(mode, outDir)],
    define: {
      __WEBAGENT_DEFAULT_BACKEND__: JSON.stringify(DEFAULT_BACKEND),
      __WEBAGENT_BENCH_ORIGINS__: JSON.stringify(mode === 'bench' ? BENCH_ORIGINS : []),
    },
    build: {
      outDir,
      emptyOutDir: true,
      target: 'chrome116',
      modulePreload: false,
      rollupOptions: {
        input: {
          sidepanel: resolve(__dirname, 'sidepanel.html'),
          options: resolve(__dirname, 'options.html'),
          'service-worker': resolve(__dirname, 'src/service-worker.ts'),
        },
        output: {
          entryFileNames: (chunk) => (chunk.name === 'service-worker' ? 'service-worker.js' : 'assets/[name]-[hash].js'),
        },
      },
    },
test: { environment: 'jsdom', globals: true },
  }
})
