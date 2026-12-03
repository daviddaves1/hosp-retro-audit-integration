import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import type { UserManager } from 'oidc-client-ts'
import { useState } from 'react'
import { createBrowserRouter, RouterProvider } from 'react-router'

import { AuthProvider } from '@/auth/AuthProvider'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'

import { routes } from './routes'

export function App({ manager, queryClient }: { manager: UserManager; queryClient: QueryClient }) {
  const [router] = useState(() => createBrowserRouter(routes))
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider manager={manager}>
        <TooltipProvider>
          <RouterProvider router={router} />
          <Toaster richColors closeButton />
        </TooltipProvider>
      </AuthProvider>
    </QueryClientProvider>
  )
}
