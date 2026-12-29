import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const target = process.env.VITE_API_TARGET || 'http://127.0.0.1:8124'
const proxy = { '/api': target }
export default defineConfig({
  plugins: [vue()],
  server: { proxy, port: 5174, strictPort: true },
  preview: { proxy, port: 5174, strictPort: true },
})
