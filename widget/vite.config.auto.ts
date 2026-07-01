import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Second, self-contained IIFE build for the true drop-in <script> embed. Runs after the main
// `vite.config.ts` lib build (see package.json "build") and must not wipe its output.
export default defineConfig({
  plugins: [react()],
  build: {
    outDir: 'dist',
    emptyOutDir: false,
    lib: {
      entry: 'src/auto.ts',
      formats: ['iife'],
      name: 'Copilot',
      fileName: 'copilot-embed',
    },
    rollupOptions: {
      output: {
        inlineDynamicImports: true,
      },
    },
  },
})
