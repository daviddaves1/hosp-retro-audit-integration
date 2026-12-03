import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactNode } from 'react'
import { createMemoryRouter, RouterProvider, type RouteObject } from 'react-router'

import { AuthContext, type AuthContextValue } from '@/auth/context'
import type { Principal } from '@/auth/token'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'

export const auditor: Principal = {
  username: 'auditor1',
  name: 'Ana Souza',
  roles: ['AUDITOR'],
  hospitalCode: null,
}

export const gestor: Principal = {
  username: 'gestor1',
  name: 'Gestor Um',
  roles: ['GESTOR'],
  hospitalCode: null,
}

/** Renderiza rotas com sessão falsa, React Query sem retry e o Toaster (para ler os avisos). */
export function renderRoutes(
  routes: RouteObject[],
  path: string,
  principal: Principal = auditor,
): { router: ReturnType<typeof createMemoryRouter> } {
  const value: AuthContextValue = {
    state: { status: 'authenticated', principal },
    login: vi.fn(() => Promise.resolve()),
    logout: vi.fn(() => Promise.resolve()),
  }
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <AuthContext value={value}>
      <QueryClientProvider client={client}>
        <TooltipProvider>
          <RouterProvider router={router} />
          <Toaster />
        </TooltipProvider>
      </QueryClientProvider>
    </AuthContext>,
  )
  return { router }
}

export function page(path: string, element: ReactNode): RouteObject {
  return { path, element }
}
