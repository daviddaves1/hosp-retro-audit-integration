import type { RouteObject } from 'react-router'

import { CALLBACK_PATH, SIGNED_OUT_PATH } from '@/auth/oidc'
import { RequireAuth, RequireRole } from '@/auth/RequireAuth'
import { AuthCallback } from '@/pages/AuthCallback'
import { HomeRedirect } from '@/pages/HomeRedirect'
import { NotFound } from '@/pages/NotFound'
import { PlannedPage } from '@/pages/PlannedPage'
import { SignedOut } from '@/pages/SignedOut'

import { AppShell } from './layout/AppShell'
import { NAV } from './nav'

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
          <RequireRole roles={item.roles}>
            <PlannedPage item={item} />
          </RequireRole>
        ),
      })),
      { path: '*', element: <NotFound /> },
    ],
  },
]
