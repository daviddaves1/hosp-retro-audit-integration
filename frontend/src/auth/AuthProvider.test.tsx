import { render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { User, type UserManager } from 'oidc-client-ts'

import { useAuth } from './context'
import { AuthProvider } from './AuthProvider'
import { fakeJwt } from '@/test/jwt'

function fakeManager(overrides: Partial<Record<string, unknown>> = {}) {
  const off = () => undefined
  return {
    getUser: vi.fn(() => Promise.resolve(null)),
    signinRedirect: vi.fn(() => Promise.resolve()),
    signinCallback: vi.fn(),
    signoutRedirect: vi.fn(() => Promise.resolve()),
    removeUser: vi.fn(() => Promise.resolve()),
    events: {
      addUserLoaded: vi.fn(() => off),
      addUserUnloaded: vi.fn(() => off),
      addSilentRenewError: vi.fn(() => off),
    },
    ...overrides,
  } as unknown as UserManager
}

function Probe() {
  const { state, login } = useAuth()
  return (
    <>
      <span>{state.status === 'authenticated' ? state.principal.username : state.status}</span>
      {state.status === 'anonymous' && state.error && <span>{state.error}</span>}
      <button onClick={() => void login('/regras')}>entrar</button>
    </>
  )
}

describe('AuthProvider', () => {
  it('sem usuário em memória fica anônimo', async () => {
    render(
      <AuthProvider manager={fakeManager()}>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('anonymous')).toBeInTheDocument()
  })

  it('no callback troca o código por token uma vez só, mesmo no StrictMode', async () => {
    window.history.pushState({}, '', '/auth/callback?code=abc&state=xyz')
    const user = new User({
      access_token: fakeJwt({ preferred_username: 'auditor1' }),
      token_type: 'Bearer',
      profile: { sub: 'u1', iss: 'http://idp', aud: 'hospaudit-web', exp: 0, iat: 0 },
      expires_at: Math.floor(Date.now() / 1000) + 300,
      userState: '/auditoria/fila',
    })
    const signinCallback = vi.fn(() => Promise.resolve(user))
    render(
      <StrictMode>
        <AuthProvider manager={fakeManager({ signinCallback })}>
          <Probe />
        </AuthProvider>
      </StrictMode>,
    )
    expect(await screen.findByText('auditor1')).toBeInTheDocument()
    expect(signinCallback).toHaveBeenCalledOnce()
    window.history.pushState({}, '', '/')
  })

  it('com usuário em memória lê o principal do access token', async () => {
    const user = new User({
      access_token: fakeJwt({ preferred_username: 'auditor1' }),
      token_type: 'Bearer',
      profile: { sub: 'u1', iss: 'http://idp', aud: 'hospaudit-web', exp: 0, iat: 0 },
      expires_at: Math.floor(Date.now() / 1000) + 300,
    })
    const manager = fakeManager({ getUser: vi.fn(() => Promise.resolve(user)) })
    render(
      <AuthProvider manager={manager}>
        <Probe />
      </AuthProvider>,
    )
    expect(await screen.findByText('auditor1')).toBeInTheDocument()
  })

  it('Keycloak fora do ar vira mensagem, não tela presa em "Entrando"', async () => {
    const signinRedirect = vi.fn(() => Promise.reject(new Error('Failed to fetch')))
    const manager = fakeManager({ signinRedirect })
    render(
      <AuthProvider manager={manager}>
        <Probe />
      </AuthProvider>,
    )
    await screen.findByText('anonymous')
    screen.getByRole('button', { name: 'entrar' }).click()
    await waitFor(() => {
      expect(screen.getByText(/servidor de identidade/)).toBeInTheDocument()
    })
    expect(signinRedirect).toHaveBeenCalledWith({ state: '/regras' })
  })
})
