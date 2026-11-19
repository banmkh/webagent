/// <reference types="vitest" />
// Extension pages + service worker. The content script is a separate IIFE build
// (vite.content.config.ts) because content scripts cannot be ES modules.
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const BENCH_ORIGINS: string[] = JSON.parse(readFileSync(resolve(__dirname, '../bench/origins.json'), 'utf8')).origins

// Writes dist*/manifest.json from public/manifest.json. Only `--mode bench` adds static host
// permissions for the bench origins; the production manifest has none (per-site user grants).
function manifest(mode: string, outDir: string): Plugin {
  return {
    name: 'webagent-manifest',
    apply: 'build',
    closeBundle() {
      const m = JSON.parse(readFileSync(resolve(__dirname, 'public/manifest.json'), 'utf8'))
      if (mode === 'bench') m.host_permissions = BENCH_ORIGINS.map((o) => `${o}/*`)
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
      __WEBAGENT_DEFAULT_BACKEND__: JSON.stringify(process.env.WEBAGENT_BACKEND ?? 'https://52-64-113-23.sslip.io'),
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
