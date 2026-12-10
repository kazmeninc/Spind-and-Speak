import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  base: './',
  build: {
    rollupOptions: {
      // Two pages: the app (index.html) and the marketing page (landing.html).
      input: {
        main: 'index.html',
        landing: 'landing.html',
      },
    },
  },
})
