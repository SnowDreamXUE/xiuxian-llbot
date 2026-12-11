import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import { mockApiServer } from './mock'

export default defineConfig(({ mode }) => ({
  base: '/',
  plugins: mode === 'mock' ? [vue(), mockApiServer()] : [vue()],
  build: {
    outDir: '../webui',
    emptyOutDir: true,
  },
  // mock 模式由 dev-server 中间件接管 /api，普通模式继续代理到真实后端
  server: mode === 'mock' ? {} : {
    proxy: {
      '/api': 'http://127.0.0.1:8810',
    },
  },
}))
