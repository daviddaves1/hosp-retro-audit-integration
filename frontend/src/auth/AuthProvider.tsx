import type { User, UserManager } from 'oidc-client-ts'
import { useCallback, useEffect, useMemo, useState, type ReactNode } from 'react'

import { setAuthHandlers } from '@/api/client'

import { AuthContext, type AuthContextValue, type AuthState } from './context'
import { CALLBACK_PATH } from './oidc'
import { principalFromAccessToken } from './token'

function stateFromUser(user: User | null, returnTo?: string): AuthState {
  if (!user || user.expired) return { status: 'anonymous' }
  try {
    return {
      status: 'authenticated',
      principal: principalFromAccessToken(user.access_token),
      returnTo,
    }
  } catch {
    return { status: 'anonymous', error: 'Token inválido recebido do servidor de identidade.' }
  }
}

function returnToFrom(user: User | undefined): string | undefined {
  const state: unknown = user?.state
  return typeof state === 'string' && state.startsWith('/') && !state.startsWith('//')
    ? state
    : undefined
}

/**
 * O código de autorização só pode ser trocado por token uma vez. O efeito do React pode rodar
 * duas vezes (StrictMode em dev, remontagem), então as execuções compartilham a mesma troca.
 */
const callbacks = new WeakMap<UserManager, Promise<User | undefined>>()

export function signinCallbackOnce(manager: UserManager): Promise<User | undefined> {
  let pending = callbacks.get(manager)
  if (!pending) {
    pending = manager.signinCallback()
    callbacks.set(manager, pending)
  }
  return pending
}

export function AuthProvider({ manager, children }: { manager: UserManager; children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })

  const login = useCallback(
    async (returnTo?: string) => {
      try {
        await manager.signinRedirect({ state: returnTo ?? '/' })
      } catch {
        setState({
          status: 'anonymous',
          error: 'Não foi possível falar com o servidor de identidade. Tente de novo em instantes.',
        })
      }
    },
    [manager],
  )
  const logout = useCallback(async () => {
    const user = await manager.getUser()
    await manager.removeUser()
    await manager.signoutRedirect({ id_token_hint: user?.id_token })
  }, [manager])

  useEffect(() => {
    let active = true
    const update = (next: AuthState) => {
      if (active) setState(next)
    }
    const init = async () => {
      if (window.location.pathname === CALLBACK_PATH) {
        try {
          const user = await signinCallbackOnce(manager)
          update(stateFromUser(user ?? null, returnToFrom(user)))
        } catch {
          update({ status: 'anonymous', error: 'Não foi possível concluir o login.' })
        }
        return
      }
      update(stateFromUser(await manager.getUser()))
    }
    void init()

    const offLoaded = manager.events.addUserLoaded((user) => {
      update(stateFromUser(user))
    })
    const offUnloaded = manager.events.addUserUnloaded(() => {
      update({ status: 'anonymous' })
    })
    const offRenewError = manager.events.addSilentRenewError(() => {
      void manager.removeUser()
    })
    return () => {
      active = false
      offLoaded()
      offUnloaded()
      offRenewError()
    }
  }, [manager])

  useEffect(() => {
    setAuthHandlers({
      getAccessToken: async () => (await manager.getUser())?.access_token,
      onUnauthorized: () => {
        void manager.removeUser()
      },
    })
  }, [manager])

  const value = useMemo<AuthContextValue>(() => ({ state, login, logout }), [state, login, logout])
  return <AuthContext value={value}>{children}</AuthContext>
}
