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

export const RulesPage = lazy(() =>
  import('@/features/gestor/RulesPage').then((m) => ({ default: m.RulesPage })),
)
export const IndicatorsPage = lazy(() =>
  import('@/features/gestor/IndicatorsPage').then((m) => ({ default: m.IndicatorsPage })),
)
export const ProvidersPage = lazy(() =>
  import('@/features/gestor/ProvidersPage').then((m) => ({ default: m.ProvidersPage })),
)
export const AuditLogPage = lazy(() =>
  import('@/features/gestor/AuditLogPage').then((m) => ({ default: m.AuditLogPage })),
)
export const DeadJobsPage = lazy(() =>
  import('@/features/gestor/DeadJobsPage').then((m) => ({ default: m.DeadJobsPage })),
)

export const ProviderAccountsPage = lazy(() =>
  import('@/features/prestador/AccountsPage').then((m) => ({ default: m.AccountsPage })),
)
export const ProviderAccountPage = lazy(() =>
  import('@/features/prestador/ProviderAccountPage').then((m) => ({
    default: m.ProviderAccountPage,
  })),
)
export const NotificationsPage = lazy(() =>
  import('@/features/prestador/NotificationsPage').then((m) => ({ default: m.NotificationsPage })),
)

/** Exige o papel e mostra um esqueleto enquanto o código da tela chega. */
export function Guarded({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  return (
    <RequireRole roles={roles}>
      <Suspense fallback={<Skeleton className="h-64 w-full" />}>{children}</Suspense>
    </RequireRole>
  )
}
