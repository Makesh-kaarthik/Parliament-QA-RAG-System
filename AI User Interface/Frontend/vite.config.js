import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/ask': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/models': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/health': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/mongo-status': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/mongo-stats': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/mongo-debug': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/indexed-pdfs': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/xlsx': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/index': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/uploaded-pdf/view': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
      '/uploaded-pdf': {
        target: 'http://localhost:8000',
        changeOrigin: true,
      },
    }
  }
})