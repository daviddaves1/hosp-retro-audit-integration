import { useEffect, type ReactNode } from 'react'
import { useLocation } from 'react-router'

import { Button } from '@/components/ui/button'
import { FullPageMessage } from '@/pages/FullPageMessage'

import { useAuth, usePrincipal } from './context'
import { hasAnyRole, type Role } from './token'

/** Sem sessão: vai ao Keycloak e volta para a mesma tela. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { state, login } = useAuth()
  const location = useLocation()
  const returnTo = `${location.pathname}${location.search}`
  const shouldRedirect = state.status === 'anonymous' && !state.error

  useEffect(() => {
    if (shouldRedirect) void login(returnTo)
  }, [shouldRedirect, login, returnTo])

  if (state.status === 'authenticated') return children
  if (state.status === 'anonymous' && state.error) {
    return (
      <FullPageMessage title="Não foi possível entrar" description={state.error}>
        <Button onClick={() => void login(returnTo)}>Tentar novamente</Button>
      </FullPageMessage>
    )
  }
  return <FullPageMessage title="Entrando…" description="Conferindo sua sessão." loading />
}

export function RequireRole({ roles, children }: { roles: readonly Role[]; children: ReactNode }) {
  const principal = usePrincipal()
  if (hasAnyRole(principal, roles)) return children
  return (
    <FullPageMessage
      title="Acesso negado"
      description="Seu perfil não tem acesso a esta tela."
      embedded
    />
  )
}
