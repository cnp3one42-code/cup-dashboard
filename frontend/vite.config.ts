import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

const rawBase = process.env.VITE_BASE_PATH || '/'
const base = rawBase.endsWith('/') ? rawBase : `${rawBase}/`
const apiBase = base.endsWith('/') ? base : `${base}/`

export default defineConfig({
  base,
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      [`${apiBase}api`]: {
        target: 'http://127.0.0.1:8010',
        changeOrigin: true,
      },
    },
  },
})
