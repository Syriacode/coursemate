import react from '@vitejs/plugin-react'
// Vite's defineConfig, plus the type of the `test` block
import { defineConfig } from 'vitest/config'

const api = 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  // the Python server serves what is built here
  build: { outDir: '../coursemate/static', emptyOutDir: true },
  // While developing, requests for these paths are passed on to the Python server
  server: { proxy: { '/api': api, '/auth': api } },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'] },
})
