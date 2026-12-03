import { Navigate } from 'react-router'

import { useAuth } from '@/auth/context'
import { Button } from '@/components/ui/button'

import { FullPageMessage } from './FullPageMessage'

/** Retorno do Keycloak: o AuthProvider troca o código pelo token; aqui só se volta à tela de origem. */
export function AuthCallback() {
  const { state, login } = useAuth()
  if (state.status === 'authenticated') return <Navigate to={state.returnTo ?? '/'} replace />
  if (state.status === 'anonymous') {
    return (
      <FullPageMessage title="Não foi possível entrar" description={state.error}>
        <Button onClick={() => void login('/')}>Entrar novamente</Button>
      </FullPageMessage>
    )
  }
  return <FullPageMessage title="Entrando…" description="Concluindo o login." loading />
}
