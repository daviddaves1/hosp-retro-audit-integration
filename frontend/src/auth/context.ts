import { createContext, useContext } from 'react'

import type { Principal } from './token'

export type AuthState =
  | { status: 'loading' }
  | { status: 'anonymous'; error?: string }
  | { status: 'authenticated'; principal: Principal; returnTo?: string }

export interface AuthContextValue {
  state: AuthState
  /** Vai ao Keycloak; depois do login volta para `returnTo`. */
  login: (returnTo?: string) => Promise<void>
  /** Encerra a sessão no Keycloak (endpoint de logout) e descarta o token da memória. */
  logout: () => Promise<void>
}

export const AuthContext = createContext<AuthContextValue | null>(null)

/** Usuário logado, para telas dentro de <RequireAuth> (a rota pai já garantiu a sessão). */
export function usePrincipal(): Principal {
  const { state } = useAuth()
  if (state.status !== 'authenticated') throw new Error('usePrincipal fora de <RequireAuth>')
  return state.principal
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext)
  if (value === null) throw new Error('useAuth precisa estar dentro de <AuthProvider>')
  return value
}
