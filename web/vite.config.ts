import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Relative base: the same build works on GitHub Pages under any repository name, or on any static host.
export default defineConfig({ base: './', plugins: [react()], server: { port: 5173 } })
