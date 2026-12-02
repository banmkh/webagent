/// <reference types="vitest" />
// Extension pages + service worker. The content script is a separate IIFE build
// (vite.content.config.ts) because content scripts cannot be ES modules.
import { readFileSync, writeFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { defineConfig, type Plugin } from 'vite'

const DEFAULT_BACKEND = process.env.WEBAGENT_BACKEND ?? 'https://15-135-180-252.sslip.io'
const BENCH_ORIGINS: string[] = JSON.parse(readFileSync(resolve(__dirname, '../bench/origins.json'), 'utf8')).origins

// Every build gets its own version, MAJOR.MINOR.<days since 2026-01-01>.<minute of the day> (UTC).
// Chrome keeps running an installed service worker while the manifest version is the same: a user's
// browser ran a nine-day-old worker against a newer panel because every build said 0.1.0.
function buildVersion(now = new Date()): string {
  const base = JSON.parse(readFileSync(resolve(__dirname, 'public/manifest.json'), 'utf8')).version as string
  const days = Math.floor((now.getTime() - Date.UTC(2026, 0, 1)) / 86_400_000)
  return `${base.split('.').slice(0, 2).join('.')}.${days}.${now.getUTCHours() * 60 + now.getUTCMinutes()}`
}

// Writes dist*/manifest.json from public/manifest.json. Only `--mode bench` adds static host
// permissions for the bench origins; the production manifest has none (per-site user grants).
function manifest(mode: string, outDir: string, version: string): Plugin {
  return {
    name: 'webagent-manifest',
    apply: 'build',
    closeBundle() {
      const m = JSON.parse(readFileSync(resolve(__dirname, 'public/manifest.json'), 'utf8'))
      m.version = version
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
  const version = buildVersion()
  return {
    publicDir: false,
    plugins: [manifest(mode, outDir, version)],
    define: {
      __WEBAGENT_VERSION__: JSON.stringify(version),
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
