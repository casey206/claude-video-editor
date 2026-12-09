// 純瀏覽器 UI 預覽用（window.api 會退化為 mock），開發驗證版面
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { resolve } from 'path'

export default defineConfig({
  root: resolve(__dirname, 'src/renderer'),
  plugins: [react()],
  resolve: {
    alias: { '@engine': resolve(__dirname, 'engine') }
  }
})
