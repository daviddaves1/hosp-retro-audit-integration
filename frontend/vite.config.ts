/// <reference types="vitest/config" />
import { existsSync, readFileSync } from 'node:fs'
import { Agent } from 'node:https'
import { fileURLToPath, URL } from 'node:url'

import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type ProxyOptions } from 'vite'

// Em desenvolvimento, /api vai para o gateway nginx (https://localhost:8443), conferindo o
// certificado com a CA de dev (infra/scripts/gen-dev-certs.sh). A verificação TLS nunca é desligada.
const GATEWAY = process.env.HOSPAUDIT_GATEWAY ?? 'https://localhost:8443'
const DEV_CA = fileURLToPath(new URL('../infra/certs/ca.crt', import.meta.url))

function apiProxy(): Record<string, ProxyOptions> {
  if (!existsSync(DEV_CA)) {
    console.warn(
      `[hospaudit] CA de dev não encontrada em ${DEV_CA}: rode infra/scripts/gen-dev-certs.sh ` +
        'para o proxy /api funcionar.',
    )
    return {}
  }
  return {
    '/api': {
      target: GATEWAY,
      changeOrigin: true,
      secure: true,
      agent: new Agent({ ca: readFileSync(DEV_CA), keepAlive: true }),
    },
  }
}

/** Módulos de node_modules dos pacotes dados (separador / ou \, para o build no Windows). */
function vendor(...packages: string[]): (id: string) => boolean {
  return (id) => {
    const path = id.replaceAll('\\', '/')
    return packages.some((name) => path.includes(`/node_modules/${name}/`))
  }
}

export default defineConfig(({ command }) => ({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: {
    port: 5173, // a mesma porta cadastrada no client hospaudit-web do Keycloak
    strictPort: true,
    proxy: command === 'serve' ? apiProxy() : undefined,
  },
  build: {
    sourcemap: false,
    rolldownOptions: {
      output: {
        // Bibliotecas em pedaços próprios: mudam pouco e ficam no cache do navegador entre versões.
        codeSplitting: {
          groups: [
            { name: 'react', test: vendor('react', 'react-dom', 'react-router', 'scheduler') },
            { name: 'ui', test: vendor('radix-ui', '@radix-ui', 'lucide-react', 'sonner') },
            { name: 'data', test: vendor('@tanstack', 'openapi-fetch', 'oidc-client-ts') },
          ],
        },
      },
    },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['./src/test/setup.ts'],
    css: false,
    restoreMocks: true,
  },
}))
