import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  server: {
    port: 3000,
    proxy: {
      '/question': 'http://127.0.0.1:8000',
      '/compare-documents': 'http://127.0.0.1:8000',
      '/upload-file': 'http://127.0.0.1:8000',
      '/documents': 'http://127.0.0.1:8000',
      '/indexes': 'http://127.0.0.1:8000',
      '/speech-to-text': 'http://127.0.0.1:8000',
      '/memory': 'http://127.0.0.1:8000',
      '/data': 'http://127.0.0.1:8000',
    }
  }
})
