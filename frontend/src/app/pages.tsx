import { lazy, Suspense, type ReactNode } from 'react'

import { RequireRole } from '@/auth/RequireAuth'
import type { Role } from '@/auth/token'
import { Skeleton } from '@/components/ui/skeleton'

// Telas carregadas sob demanda: cada perfil baixa só o código das telas que abre.
export const QueuePage = lazy(() =>
  import('@/features/auditor/QueuePage').then((m) => ({ default: m.QueuePage })),
)
export const AlertsPage = lazy(() =>
  import('@/features/auditor/AlertsPage').then((m) => ({ default: m.AlertsPage })),
)
export const AccountPage = lazy(() =>
  import('@/features/auditor/AccountPage').then((m) => ({ default: m.AccountPage })),
)

/** Exige o papel e mostra um esqueleto enquanto o código da tela chega. */
export function Guarded({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  return (
    <RequireRole roles={roles}>
      <Suspense fallback={<Skeleton className="h-64 w-full" />}>{children}</Suspense>
    </RequireRole>
  )
}
