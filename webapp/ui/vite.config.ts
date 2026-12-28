import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    // 'three' is the copy vendored for the classic page (r160), shared with models/arm3d, rather than a second copy from npm
    alias: { '@': path.resolve(__dirname, './src'), three: path.resolve(__dirname, '../vendor/three.module.js') },
  },
  // In development the Python backend (webapp/serve.py --arm ...) answers /api; once built, serve.py serves this site itself.
  server: { proxy: { '/api': 'http://127.0.0.1:8765' } },
})
