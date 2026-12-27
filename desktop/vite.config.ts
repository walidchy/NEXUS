import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  // Tauri expects this port and wants its own messages to stay on the screen.
  server: { port: 1420, strictPort: true },
  clearScreen: false,
  build: {
    target: 'es2023',
    // The largest file is three.js, whole: 940 kB. It is read from this computer's disk, and only by a window
    // that draws the core in 3D. Anything else that grows past this is worth a warning.
    chunkSizeWarningLimit: 1000,
    rolldownOptions: {
      // The flow editor brings the runtime of the React compiler, which begins with a note for that compiler
      // ("use no memo"). Nothing here compiles a library, so the note being dropped changes nothing.
      onLog(level, log, print) {
        if (log.code === 'MODULE_LEVEL_DIRECTIVE' && log.message.includes('react-compiler-runtime')) return
        print(level, log)
      },
      output: {
        codeSplitting: {
          groups: [
            { name: 'scene', test: /node_modules[\\/](three|@react-three)[\\/]/ },
            { name: 'flow', test: /node_modules[\\/]@xyflow[\\/]/ },
          ],
        },
      },
    },
  },
  test: { environment: 'jsdom', include: ['tests/**/*.test.{ts,tsx}'], setupFiles: ['tests/setup.ts'] },
})
