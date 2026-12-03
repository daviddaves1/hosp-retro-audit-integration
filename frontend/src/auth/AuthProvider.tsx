import type { User, UserManager } from 'oidc-client-ts'
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'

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

function signinCallbackOnce(manager: UserManager): Promise<User | undefined> {
  let pending = callbacks.get(manager)
  if (!pending) {
    pending = manager.signinCallback()
    callbacks.set(manager, pending)
  }
  return pending
}

export function AuthProvider({ manager, children }: { manager: UserManager; children: ReactNode }) {
  const [state, setState] = useState<AuthState>({ status: 'loading' })
  // Saindo: o signoutRedirect remove o usuário (userUnloaded) antes de deixar a página. Sem esta
  // trava, a tela protegida veria "anônimo" e iniciaria um login no meio da saída, deixando o
  // state desse login (com o verificador do PKCE) órfão no sessionStorage.
  const leaving = useRef(false)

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
    leaving.current = true
    try {
      const user = await manager.getUser()
      await manager.signoutRedirect({ id_token_hint: user?.id_token })
    } catch {
      leaving.current = false
      await manager.removeUser()
      setState({
        status: 'anonymous',
        error: 'Não foi possível encerrar a sessão no servidor de identidade. Feche o navegador.',
      })
    }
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
    // States de login que ficaram para trás (aba fechada no meio do login etc.), após 15 minutos.
    void manager.clearStaleState().catch(() => undefined)

    const offLoaded = manager.events.addUserLoaded((user) => {
      update(stateFromUser(user))
    })
    const offUnloaded = manager.events.addUserUnloaded(() => {
      if (!leaving.current) update({ status: 'anonymous' })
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
