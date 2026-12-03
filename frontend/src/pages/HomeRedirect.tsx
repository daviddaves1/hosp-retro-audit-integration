import { Navigate } from 'react-router'

import { homeFor } from '@/app/nav'
import { usePrincipal } from '@/auth/context'

import { FullPageMessage } from './FullPageMessage'

export function HomeRedirect() {
  const home = homeFor(usePrincipal())
  if (home) return <Navigate to={home} replace />
  return (
    <FullPageMessage
      title="Nenhuma tela para o seu perfil"
      description="A integração da operadora é feita entre sistemas, sem tela."
      embedded
    />
  )
}
