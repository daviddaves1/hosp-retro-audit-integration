import { render, screen } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'

import { AuthContext, type AuthContextValue } from '@/auth/context'
import type { Principal } from '@/auth/token'
import { TooltipProvider } from '@/components/ui/tooltip'

import { routes } from './routes'

function renderAt(path: string, principal: Principal) {
  const value: AuthContextValue = {
    state: { status: 'authenticated', principal },
    login: vi.fn(() => Promise.resolve()),
    logout: vi.fn(() => Promise.resolve()),
  }
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  render(
    <AuthContext value={value}>
      <TooltipProvider>
        <RouterProvider router={router} />
      </TooltipProvider>
    </AuthContext>,
  )
  return router
}

const auditor: Principal = {
  username: 'auditor1',
  name: 'Ana Souza',
  roles: ['AUDITOR'],
  hospitalCode: null,
}
const faturista: Principal = {
  username: 'faturista1',
  name: 'Faturista Um',
  roles: ['HOSPITAL'],
  hospitalCode: 'HOSP-A',
}

describe('rotas', () => {
  it('a raiz leva o auditor para a fila, com o menu do perfil', async () => {
    const router = renderAt('/', auditor)
    expect(await screen.findByRole('heading', { name: 'Fila de contas' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/auditoria/fila')
    expect(screen.getByRole('link', { name: 'Alertas de prazo' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Indicadores' })).not.toBeInTheDocument()
    expect(
      screen.getByText('Esta tela será entregue no item S1-FE-04 do ROADMAP.'),
    ).toBeInTheDocument()
  })

  it('faturista vê o hospital no topo e não abre tela do gestor', async () => {
    renderAt('/gestao/indicadores', faturista)
    expect(await screen.findByText('Acesso negado')).toBeInTheDocument()
    expect(screen.getByText('HOSP-A')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Contas' })).toBeInTheDocument()
  })

  it('caminho desconhecido mostra página não encontrada', async () => {
    renderAt('/nao-existe', auditor)
    expect(await screen.findByText('Página não encontrada')).toBeInTheDocument()
  })
})
