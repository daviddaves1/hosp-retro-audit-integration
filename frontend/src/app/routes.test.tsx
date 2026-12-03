import { screen } from '@testing-library/react'

import type { Principal } from '@/auth/token'
import { stubFetch } from '@/test/fetch'
import { auditor, renderRoutes } from '@/test/render'

import { routes } from './routes'

function renderAt(path: string, principal: Principal) {
  return renderRoutes(routes, path, principal).router
}
const faturista: Principal = {
  username: 'faturista1',
  name: 'Faturista Um',
  roles: ['HOSPITAL'],
  hospitalCode: 'HOSP-A',
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('rotas', () => {
  it('a raiz leva o auditor para a fila real, com o menu do perfil', async () => {
    stubFetch({ 'GET /api/v1/audit/queue': { body: [] } })
    const router = renderAt('/', auditor)
    expect(await screen.findByRole('heading', { name: 'Fila de contas' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/auditoria/fila')
    expect(screen.getByRole('link', { name: 'Alertas de prazo' })).toBeInTheDocument()
    expect(screen.queryByRole('link', { name: 'Indicadores' })).not.toBeInTheDocument()
    expect(await screen.findByText('Nenhuma conta na fila')).toBeInTheDocument()
  })

  it('tela ainda não entregue mostra o item do ROADMAP', async () => {
    renderAt('/prestador/contas', faturista)
    expect(await screen.findByText(/será entregue no item S2-FE-03/)).toBeInTheDocument()
  })

  it('faturista não abre a mesa do auditor', async () => {
    renderAt('/auditoria/contas/abc', faturista)
    expect(await screen.findByText('Acesso negado')).toBeInTheDocument()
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
