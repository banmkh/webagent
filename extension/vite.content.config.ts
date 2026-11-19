import { resolve } from 'node:path'
import { defineConfig } from 'vite'

// Content script: one classic IIFE file (no import/export), appended to the pages build.
export default defineConfig(({ mode }) => ({
  publicDir: false,
  build: {
    outDir: mode === 'bench' ? 'dist-bench' : 'dist',
    emptyOutDir: false,
    target: 'chrome116',
    lib: { entry: resolve(__dirname, 'src/content.ts'), name: 'WebAgentContent', formats: ['iife'], fileName: () => 'content.js' },
  },
}))
