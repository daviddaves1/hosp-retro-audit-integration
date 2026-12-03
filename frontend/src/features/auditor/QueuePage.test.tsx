import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { stubFetch } from '@/test/fetch'
import { ACCOUNT_ID, queueEntry } from '@/test/contas'
import { page, renderRoutes } from '@/test/render'

import { AlertsPage } from './AlertsPage'
import { QueuePage } from './QueuePage'

const routes = [
  page('/auditoria/fila', <QueuePage />),
  page('/auditoria/contas/:accountId', <p>mesa da conta</p>),
]

afterEach(() => {
  vi.restoreAllMocks()
})

describe('fila do auditor', () => {
  it('assume a conta livre e abre a mesa', async () => {
    const calls = stubFetch({
      'GET /api/v1/audit/queue': { body: [queueEntry()] },
      [`POST /api/v1/audit/accounts/${ACCOUNT_ID}/claim`]: { body: {} },
    })
    const { router } = renderRoutes(routes, '/auditoria/fila')
    const row = (await screen.findByText('CT-CARDIO-0001')).closest('tr')
    if (!row) throw new Error('linha da fila')
    expect(within(row).getByText('HOSP-A')).toBeInTheDocument()
    await userEvent.click(within(row).getByRole('button', { name: 'Assumir' }))
    expect(await screen.findByText('mesa da conta')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe(`/auditoria/contas/${ACCOUNT_ID}`)
    expect(calls.map((c) => `${c.method} ${c.path}`)).toContain(
      `POST /api/v1/audit/accounts/${ACCOUNT_ID}/claim`,
    )
  })

  it('conta minha abre direto; conta de outro auditor só mostra com quem está', async () => {
    stubFetch({
      'GET /api/v1/audit/queue': {
        body: [
          queueEntry({ assigned_auditor: 'auditor1' }),
          queueEntry({ account_id: 'outra', external_id: 'CT-2', assigned_auditor: 'auditor2' }),
        ],
      },
    })
    renderRoutes(routes, '/auditoria/fila')
    expect(await screen.findByRole('button', { name: 'Abrir' })).toBeInTheDocument()
    expect(screen.getByText('Com auditor2')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Assumir' })).not.toBeInTheDocument()
  })

  it('"Só minhas" pede a fila com mine=true', async () => {
    const urls: string[] = []
    stubFetch({
      'GET /api/v1/audit/queue': (request) => {
        urls.push(new URL(request.url, 'http://localhost').search)
        return { body: [] }
      },
    })
    renderRoutes(routes, '/auditoria/fila')
    expect(await screen.findByText('Não há contas aguardando revisão.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('radio', { name: 'Só minhas' }))
    expect(await screen.findByText('Você não está com nenhuma conta agora.')).toBeInTheDocument()
    expect(urls.some((u) => u.includes('mine=true'))).toBe(true)
  })

  it('falha ao assumir vira aviso, sem sair da fila', async () => {
    stubFetch({
      'GET /api/v1/audit/queue': { body: [queueEntry()] },
      [`POST /api/v1/audit/accounts/${ACCOUNT_ID}/claim`]: {
        status: 409,
        body: { title: 'Conta já atribuída' },
      },
    })
    const { router } = renderRoutes(routes, '/auditoria/fila')
    await userEvent.click(await screen.findByRole('button', { name: 'Assumir' }))
    expect(await screen.findByText(/Conta já atribuída/)).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/auditoria/fila')
  })
})

describe('alertas de prazo', () => {
  it('lista os alertas', async () => {
    stubFetch({
      'GET /api/v1/audit/alerts': {
        body: [
          {
            account_id: ACCOUNT_ID,
            kind: 'DEADLINE_SOON',
            message: 'Prazo de pagamento em 2 dias.',
            created_at: '2026-12-01T12:00:00Z',
          },
        ],
      },
    })
    renderRoutes([page('/auditoria/alertas', <AlertsPage />)], '/auditoria/alertas')
    expect(await screen.findByText('Prazo de pagamento em 2 dias.')).toBeInTheDocument()
  })
})
