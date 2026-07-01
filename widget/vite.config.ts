import { defineConfig } from 'vite'

export default defineConfig({
  build: {
    outDir: 'dist',
    lib: {
      entry: 'src/main.ts',
      name: 'CopilotWidget',
      fileName: 'copilot-widget',
    },
  },
})
