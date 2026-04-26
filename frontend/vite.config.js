import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/sites': 'http://127.0.0.1:8000',
      '/scraper': 'http://127.0.0.1:8000',
      '/celebrities': 'http://127.0.0.1:8000',
      '/benchmark': 'http://127.0.0.1:8000',
      '/auth': 'http://127.0.0.1:8000',
    },
  },
})
