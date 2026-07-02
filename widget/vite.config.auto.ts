import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Second, self-contained IIFE build for the true drop-in <script> embed. Runs after the main
// `vite.config.ts` lib build (see package.json "build") and must not wipe its output.
export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: [
      { find: 'react-dom/client', replacement: 'preact/compat/client' },
      { find: 'react-dom/test-utils', replacement: 'preact/test-utils' },
      { find: 'react-dom', replacement: 'preact/compat' },
      { find: 'react/jsx-runtime', replacement: 'preact/jsx-runtime' },
      { find: 'react/jsx-dev-runtime', replacement: 'preact/jsx-runtime' },
      { find: 'react', replacement: 'preact/compat' },
    ],
  },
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
