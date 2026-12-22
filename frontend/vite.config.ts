import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

export default defineConfig({
  plugins: [react()],
  build: { outDir: 'dist', chunkSizeWarningLimit: 900 },
  // `npm run dev` talks to a backend running on port 8000.
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8000' } },
})
