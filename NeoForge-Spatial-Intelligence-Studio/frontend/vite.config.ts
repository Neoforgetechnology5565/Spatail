import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// The production build is served by the Python backend (same origin). In `npm run dev` API calls are proxied.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { '/api': 'http://127.0.0.1:8765' } },
  build: { chunkSizeWarningLimit: 2500, sourcemap: false },
})
