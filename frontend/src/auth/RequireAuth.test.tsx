import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'

import { AuthContext, type AuthContextValue, type AuthState } from './context'
import { RequireAuth, RequireRole } from './RequireAuth'
import type { Principal } from './token'

const auditor: Principal = {
  username: 'auditor1',
  name: 'Ana',
  roles: ['AUDITOR'],
  hospitalCode: null,
}

function renderWith(state: AuthState, ui: React.ReactNode, path = '/auditoria/fila?ordem=prazo') {
  const value: AuthContextValue = {
    state,
    login: vi.fn(() => Promise.resolve()),
    logout: vi.fn(() => Promise.resolve()),
  }
  render(
    <AuthContext value={value}>
      <MemoryRouter initialEntries={[path]}>{ui}</MemoryRouter>
    </AuthContext>,
  )
  return value
}

describe('RequireAuth', () => {
  it('sem sessão vai ao login e guarda a tela de origem', () => {
    const auth = renderWith({ status: 'anonymous' }, <RequireAuth>conteúdo</RequireAuth>)
    expect(auth.login).toHaveBeenCalledWith('/auditoria/fila?ordem=prazo')
    expect(screen.queryByText('conteúdo')).not.toBeInTheDocument()
    expect(screen.getByText('Entrando…')).toBeInTheDocument()
  })

  it('enquanto carrega não redireciona', () => {
    const auth = renderWith({ status: 'loading' }, <RequireAuth>conteúdo</RequireAuth>)
    expect(auth.login).not.toHaveBeenCalled()
  })

  it('com erro de login mostra o motivo e só tenta de novo por clique', async () => {
    const auth = renderWith(
      { status: 'anonymous', error: 'Não foi possível concluir o login.' },
      <RequireAuth>conteúdo</RequireAuth>,
    )
    expect(auth.login).not.toHaveBeenCalled()
    expect(screen.getByText('Não foi possível concluir o login.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Tentar novamente' }))
    expect(auth.login).toHaveBeenCalledOnce()
  })

  it('com sessão mostra a tela', () => {
    renderWith({ status: 'authenticated', principal: auditor }, <RequireAuth>conteúdo</RequireAuth>)
    expect(screen.getByText('conteúdo')).toBeInTheDocument()
  })
})

describe('RequireRole', () => {
  it('libera o papel certo e nega os demais', () => {
    renderWith(
      { status: 'authenticated', principal: auditor },
      <>
        <RequireRole roles={['AUDITOR']}>fila</RequireRole>
        <RequireRole roles={['GESTOR']}>indicadores</RequireRole>
      </>,
    )
    expect(screen.getByText('fila')).toBeInTheDocument()
    expect(screen.queryByText('indicadores')).not.toBeInTheDocument()
    expect(screen.getByText('Acesso negado')).toBeInTheDocument()
  })
})
