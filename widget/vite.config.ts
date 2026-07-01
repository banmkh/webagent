/// <reference types="vitest" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    lib: {
      entry: 'src/embed.ts',
      name: 'CopilotWidget',
      fileName: 'copilot-widget',
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
  },
})
