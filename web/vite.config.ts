import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// base './' so the build works from any static host or sub-path
export default defineConfig({
  plugins: [react()],
  base: './',
})
