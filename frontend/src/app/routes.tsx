import type { ReactNode } from 'react'
import type { RouteObject } from 'react-router'

import { CALLBACK_PATH, SIGNED_OUT_PATH } from '@/auth/oidc'
import { RequireAuth } from '@/auth/RequireAuth'
import { AuthCallback } from '@/pages/AuthCallback'
import { HomeRedirect } from '@/pages/HomeRedirect'
import { NotFound } from '@/pages/NotFound'
import { PlannedPage } from '@/pages/PlannedPage'
import { SignedOut } from '@/pages/SignedOut'

import { AppShell } from './layout/AppShell'
import { NAV } from './nav'
import {
  AccountPage,
  AlertsPage,
  AuditLogPage,
  DeadJobsPage,
  Guarded,
  IndicatorsPage,
  NotificationsPage,
  ProviderAccountPage,
  ProviderAccountsPage,
  ProvidersPage,
  QueuePage,
  RulesPage,
} from './pages'

/** Telas já entregues, pelo caminho do menu; as demais mostram o aviso do item do ROADMAP. */
const PAGES: Partial<Record<string, ReactNode>> = {
  '/auditoria/fila': <QueuePage />,
  '/auditoria/alertas': <AlertsPage />,
  '/regras': <RulesPage />,
  '/gestao/indicadores': <IndicatorsPage />,
  '/gestao/prestadores': <ProvidersPage />,
  '/gestao/trilha': <AuditLogPage />,
  '/gestao/trabalhos': <DeadJobsPage />,
  '/prestador/contas': <ProviderAccountsPage />,
  '/prestador/notificacoes': <NotificationsPage />,
}

export const routes: RouteObject[] = [
  { path: CALLBACK_PATH, element: <AuthCallback /> },
  { path: SIGNED_OUT_PATH, element: <SignedOut /> },
  {
    path: '/',
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    children: [
      { index: true, element: <HomeRedirect /> },
      ...NAV.map((item) => ({
        path: item.path,
        element: (
          <Guarded roles={item.roles}>{PAGES[item.path] ?? <PlannedPage item={item} />}</Guarded>
        ),
      })),
      {
        path: '/auditoria/contas/:accountId',
        element: (
          <Guarded roles={['AUDITOR', 'GESTOR']}>
            <AccountPage />
          </Guarded>
        ),
      },
      {
        path: '/prestador/contas/:accountId',
        element: (
          <Guarded roles={['HOSPITAL']}>
            <ProviderAccountPage />
          </Guarded>
        ),
      },
      { path: '*', element: <NotFound /> },
    ],
  },
]
