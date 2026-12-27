import { fileURLToPath, URL } from 'node:url'
import { defineConfig, type Plugin } from 'vite'
import react from '@vitejs/plugin-react'

const jsxRuntime = fileURLToPath(new URL('./src/i18n/jsx-runtime.ts', import.meta.url))
const jsxDevRuntime = fileURLToPath(new URL('./src/i18n/jsx-dev-runtime.ts', import.meta.url))

function i18nJsxRuntimePlugin(): Plugin {
  let isServe = false
  return {
    name: 'systemmonitor-i18n-jsx-runtime',
    enforce: 'post',
    configResolved(config) {
      isServe = config.command === 'serve'
    },
    transform(code, id) {
      const normalized = id.replace(/\\/g, '/')
      if (!normalized.includes('/src/') || normalized.includes('/src/i18n/')) return null
      if (!code.includes('jsx')) return null
      let next = code
      const devTarget = isServe ? '/src/i18n/jsx-dev-runtime.ts' : jsxDevRuntime
      const prodTarget = isServe ? '/src/i18n/jsx-runtime.ts' : jsxRuntime
      next = next.replace(/(["'])react\/jsx-dev-runtime\1/g, JSON.stringify(devTarget))
      next = next.replace(/(["'])react\/jsx-runtime\1/g, JSON.stringify(prodTarget))
      next = next.replace(/\/node_modules\/\.vite\/deps\/react_jsx-dev-runtime\.js[^"']*/g, '/src/i18n/jsx-dev-runtime.ts')
      next = next.replace(/\/node_modules\/\.vite\/deps\/react_jsx-runtime\.js[^"']*/g, '/src/i18n/jsx-runtime.ts')
      return next === code ? null : { code: next, map: null }
    },
  }
}

export default defineConfig({
  plugins: [react(), i18nJsxRuntimePlugin()],
  optimizeDeps: {
    exclude: ['react/jsx-runtime', 'react/jsx-dev-runtime'],
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    proxy: { '/api': { target: 'http://127.0.0.1:5000', changeOrigin: true } },
  },
  build: {
    outDir: 'dist',
    sourcemap: false,
    rollupOptions: {
      output: {
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          charts: ['recharts'],
          icons: ['lucide-react'],
        },
      },
    },
  },
})