import { render, screen, waitFor } from '@testing-library/react'
import { StrictMode } from 'react'
import { User, type UserManager } from 'oidc-client-ts'

import { MemoryRouter } from 'react-router'

import { useAuth } from './context'
import { AuthProvider } from './AuthProvider'
import { RequireAuth } from './RequireAuth'
import { fakeJwt } from '@/test/jwt'

function fakeManager(overrides: Partial<Record<string, unknown>> = {}) {
  const off = () => undefined
  return {
    getUser: vi.fn(() => Promise.resolve(null)),
    signinRedirect: vi.fn(() => Promise.resolve()),
    signinCallback: vi.fn(),
    signoutRedirect: vi.fn(() => Promise.resolve()),
    removeUser: vi.fn(() => Promise.resolve()),
    clearStaleState: vi.fn(() => Promise.resolve()),
    events: {
      addUserLoaded: vi.fn(() => off),
      addUserUnloaded: vi.fn(() => off),
      addSilentRenewError: vi.fn(() => off),
    },
    ...overrides,
  } as unknown as UserManager
}

function Probe() {
  const { state, login, logout } = useAuth()
  return (
    <>
      <span>{state.status === 'authenticated' ? state.principal.username : state.status}</span>
      {state.status === 'anonymous' && state.error && <span>{state.error}</span>}
      <button onClick={() => void login('/regras')}>entrar</button>
      <button onClick={() => void logout()}>sair</button>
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

  it('sem sessão vai ao Keycloak uma vez só, mesmo no StrictMode', async () => {
    // Cada signinRedirect grava um state (com o verificador do PKCE) no sessionStorage; um segundo
    // redirecionamento deixaria o primeiro state órfão lá.
    const signinRedirect = vi.fn(() => new Promise<void>(() => undefined)) // a página sai daqui
    render(
      <StrictMode>
        <MemoryRouter initialEntries={['/regras']}>
          <AuthProvider manager={fakeManager({ signinRedirect })}>
            <RequireAuth>
              <span>tela</span>
            </RequireAuth>
          </AuthProvider>
        </MemoryRouter>
      </StrictMode>,
    )
    await waitFor(() => {
      expect(signinRedirect).toHaveBeenCalled()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(signinRedirect).toHaveBeenCalledOnce()
    expect(signinRedirect).toHaveBeenCalledWith({ state: '/regras' })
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

  it('ao sair não dispara um novo login (sem state órfão no sessionStorage)', async () => {
    // O signoutRedirect do oidc-client-ts remove o usuário (evento userUnloaded) antes de sair da
    // página; a tela protegida ainda montada não pode reagir indo ao login.
    let unloaded: () => void = () => undefined
    const user = new User({
      access_token: fakeJwt({ preferred_username: 'gestor1' }),
      token_type: 'Bearer',
      profile: { sub: 'u1', iss: 'http://idp', aud: 'hospaudit-web', exp: 0, iat: 0 },
      expires_at: Math.floor(Date.now() / 1000) + 300,
    })
    const signinRedirect = vi.fn(() => Promise.resolve())
    const signoutRedirect = vi.fn(() => {
      unloaded()
      return new Promise<void>(() => undefined) // a página sai para o Keycloak
    })
    const manager = fakeManager({
      getUser: vi.fn(() => Promise.resolve(user)),
      signinRedirect,
      signoutRedirect,
      events: {
        addUserLoaded: vi.fn(() => () => undefined),
        addUserUnloaded: vi.fn((cb: () => void) => {
          unloaded = cb
          return () => undefined
        }),
        addSilentRenewError: vi.fn(() => () => undefined),
      },
    })
    render(
      <MemoryRouter initialEntries={['/gestao/trilha']}>
        <AuthProvider manager={manager}>
          <RequireAuth>
            <Probe />
          </RequireAuth>
        </AuthProvider>
      </MemoryRouter>,
    )
    expect(await screen.findByText('gestor1')).toBeInTheDocument()
    screen.getByRole('button', { name: 'sair' }).click()
    await waitFor(() => {
      expect(signoutRedirect).toHaveBeenCalledOnce()
    })
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(signinRedirect).not.toHaveBeenCalled()
  })

  it('limpa no início os states de login antigos que ficaram para trás', async () => {
    const clearStaleState = vi.fn(() => Promise.resolve())
    render(
      <AuthProvider manager={fakeManager({ clearStaleState })}>
        <Probe />
      </AuthProvider>,
    )
    await screen.findByText('anonymous')
    expect(clearStaleState).toHaveBeenCalled()
  })
})
