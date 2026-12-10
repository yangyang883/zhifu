import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

export default defineConfig({
  plugins: [vue()],
  server: { proxy: { '/api': { target: process.env.PATHPILOT_PROXY_TARGET || 'http://127.0.0.1:8000', rewrite: path => path.slice(4) } } },
})
