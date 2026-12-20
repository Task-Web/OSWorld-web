import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), {
    name: 'osworld-companion-build',
    generateBundle() {
      if (process.env.VITE_TEACHER_MODE === '1' && process.env.VITE_COMPANION_MODE === '1') {
        this.emitFile({ type: 'asset', fileName: 'companion-mode.json', source:
          JSON.stringify({ schema: 'osworld.companion-frontend.v1', site: 'mailhub', companion_mode: true }) + '\n' });
      }
    },
  }],
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: './src/setupTests.js',
  },
})
