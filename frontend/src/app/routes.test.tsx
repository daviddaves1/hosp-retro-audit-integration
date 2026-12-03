import { render, screen } from '@testing-library/react'
import { InboxIcon } from 'lucide-react'

import type { Principal } from '@/auth/token'
import { PlannedPage } from '@/pages/PlannedPage'
import { stubFetch } from '@/test/fetch'
import { faturista } from '@/test/prestador'
import { auditor, renderRoutes } from '@/test/render'

import { routes } from './routes'

function renderAt(path: string, principal: Principal) {
  return renderRoutes(routes, path, principal).router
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

  it('a raiz leva o faturista para as contas do hospital', async () => {
    stubFetch({ 'GET /api/v1/provider/accounts': { body: [] } })
    const router = renderAt('/', faturista)
    expect(
      await screen.findByText('O sistema do hospital ainda não enviou contas.'),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/prestador/contas')
    expect(screen.getByRole('link', { name: 'Notificações' })).toBeInTheDocument()
  })

  it('tela ainda não entregue mostra o item do ROADMAP', () => {
    render(
      <PlannedPage
        item={{ path: '/x', label: 'Tela futura', icon: InboxIcon, roles: [], planned: 'S9-FE-01' }}
      />,
    )
    expect(screen.getByText(/será entregue no item S9-FE-01/)).toBeInTheDocument()
  })

  it('auditor não abre a conta pelo portal do hospital', async () => {
    renderAt('/prestador/contas/abc', auditor)
    expect(await screen.findByText('Acesso negado')).toBeInTheDocument()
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
