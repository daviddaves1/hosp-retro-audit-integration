import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { stubFetch } from '@/test/fetch'
import { gestor, page, renderRoutes } from '@/test/render'

import { AuditLogPage } from './AuditLogPage'
import { DeadJobsPage } from './DeadJobsPage'
import { IndicatorsPage } from './IndicatorsPage'
import { ProvidersPage } from './ProvidersPage'
import type { ComparisonRow, Hospital, Summary } from './types'

afterEach(() => {
  vi.restoreAllMocks()
})

// Valor fictício: não é segredo de nenhum ambiente.
const FAKE_SECRET = 'valor-ficticio-de-teste'

const hospital: Hospital = {
  id: 'h-1',
  code: 'HOSP-A',
  name: 'Hospital Sintético A',
  active: true,
  webhook_url: 'https://hosp-a.example.test/webhook',
  has_webhook_secret: true,
  created_at: '2026-01-10T12:00:00Z',
}

describe('prestadores', () => {
  const routes = [page('/gestao/prestadores', <ProvidersPage />)]

  it('o segredo do webhook aparece uma vez e some ao fechar', async () => {
    const calls = stubFetch({
      'GET /api/v1/admin/hospitals': { body: [hospital] },
      'POST /api/v1/admin/hospitals': {
        status: 201,
        body: { id: 'h-2', code: 'HOSP-C', webhook_secret: FAKE_SECRET },
      },
    })
    renderRoutes(routes, '/gestao/prestadores', gestor)
    expect(await screen.findByText('Hospital Sintético A')).toBeInTheDocument()
    expect(screen.getByText('Segredo configurado')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'Novo prestador' }))
    const dialog = await screen.findByRole('dialog', { name: 'Novo prestador' })
    await userEvent.type(within(dialog).getByLabelText('Código *'), 'HOSP-C')
    await userEvent.type(within(dialog).getByLabelText('Nome *'), 'Hospital Sintético C')
    await userEvent.type(within(dialog).getByLabelText('Webhook'), 'http://interno')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cadastrar' }))
    expect(within(dialog).getByText('Use um endereço https://.')).toBeInTheDocument()
    await userEvent.clear(within(dialog).getByLabelText('Webhook'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cadastrar' }))

    const secret = await screen.findByRole('dialog', { name: 'Segredo do webhook de HOSP-C' })
    expect(within(secret).getByLabelText('Segredo')).toHaveValue(FAKE_SECRET)
    expect(within(secret).getByText('Ele não aparece de novo')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      code: 'HOSP-C',
      name: 'Hospital Sintético C',
      webhook_url: null,
    })

    await userEvent.click(within(secret).getByRole('button', { name: 'Já guardei' }))
    expect(screen.queryByDisplayValue(FAKE_SECRET)).not.toBeInTheDocument()
    expect(document.body.innerHTML).not.toContain(FAKE_SECRET)
  })

  it('rotacionar pede confirmação e mostra o novo segredo', async () => {
    const calls = stubFetch({
      'GET /api/v1/admin/hospitals': { body: [hospital] },
      'PATCH /api/v1/admin/hospitals/HOSP-A': {
        body: { code: 'HOSP-A', webhook_secret: FAKE_SECRET, active: true },
      },
    })
    renderRoutes(routes, '/gestao/prestadores', gestor)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Rotacionar segredo de HOSP-A' }),
    )
    await userEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Rotacionar' }),
    )
    expect(await screen.findByDisplayValue(FAKE_SECRET)).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ rotate_webhook_secret: true })
  })

  it('editar envia só o que mudou', async () => {
    const calls = stubFetch({
      'GET /api/v1/admin/hospitals': { body: [hospital] },
      'PATCH /api/v1/admin/hospitals/HOSP-A': { body: { code: 'HOSP-A', active: false } },
    })
    renderRoutes(routes, '/gestao/prestadores', gestor)
    await userEvent.click(await screen.findByRole('button', { name: 'Editar HOSP-A' }))
    const dialog = await screen.findByRole('dialog')
    await userEvent.click(within(dialog).getByLabelText('Ativo'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByText('Prestador HOSP-A atualizado.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({
      active: false,
      rotate_webhook_secret: false,
      webhook_url: null,
    })
  })
})

describe('indicadores', () => {
  const summary: Summary = {
    period: { from: '2026-09-05', to: '2026-12-03' },
    accounts: {
      received: 40,
      rejected_on_ingestion: 2,
      by_status: { FINALIZED: 30, PENDING_REVIEW: 8 },
    },
    billing: {
      total_billed: '100000.00',
      total_glosa_effective: '4500.00',
      glosa_rate_pct: 4.5,
      glosa_reversed_after_contestation: '350.00',
      by_type: { ADMINISTRATIVA: { count: 12, amount: '3000.00' } },
    },
    times_days: {
      closing_to_finalized: 6.5,
      closing_to_payment: null,
      received_to_pre_audit: 0.1,
      review_duration: 1,
    },
    top_glosa_rules: [{ rule_code: 'TAXA_SALA_MULTIPLA', count: 5, amount: '1655.00' }],
    decisions_per_auditor: [{ auditor: 'auditor1', decisions: 21 }],
    ai_suggestions: { CONFIRMED: 3, DISMISSED: 1 },
  }
  const comparison: ComparisonRow[] = [
    {
      metric: 'glosa_rate_pct',
      label: 'Taxa de glosa efetiva (% do valor cobrado)',
      baseline: 6,
      baseline_source: 'Planilha 2025',
      current: 4.5,
      delta: -1.5,
    },
    {
      metric: 'avg_days_closing_to_payment',
      label: 'Tempo médio do fechamento da conta ao pagamento (dias)',
      baseline: null,
      baseline_source: null,
      current: null,
      delta: null,
    },
  ]

  it('mostra os números, a comparação e registra a linha de base', async () => {
    const calls = stubFetch({
      'GET /api/v1/analytics/summary': { body: summary },
      'GET /api/v1/analytics/comparison': { body: comparison },
      'PUT /api/v1/analytics/baselines/avg_days_closing_to_payment': {
        body: { metric: 'avg_days_closing_to_payment', value: '30' },
      },
    })
    renderRoutes([page('/i', <IndicatorsPage />)], '/i', gestor)
    // taxa no número principal e na coluna da comparação
    expect(await screen.findAllByText('4,5%')).toHaveLength(2)
    expect(screen.getByText('75% confirmadas pelo auditor')).toBeInTheDocument()
    // tempos médios exatos, em dias, horas e minutos
    expect(screen.getByText('6 dias e 12 h')).toBeInTheDocument()
    expect(screen.getByText('2 h e 24 min')).toBeInTheDocument()
    expect(screen.getByText('1 dia')).toBeInTheDocument()
    expect(screen.getByText(/-1,5 p\.p\. · melhor/)).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Regras que mais glosam' })).toHaveTextContent(
      'TAXA_SALA_MULTIPLA',
    )

    await userEvent.click(screen.getByRole('button', { name: /^Definir linha de base: / }))
    const dialog = await screen.findByRole('dialog', { name: 'Linha de base' })
    await userEvent.type(within(dialog).getByLabelText('Valor (dias)'), '30,5')
    await userEvent.type(within(dialog).getByLabelText('Fonte'), 'Levantamento manual 2025')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Salvar' }))
    expect(await screen.findByText('Linha de base registrada.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'PUT')?.body).toEqual({
      value: '30.5',
      unit: 'dias',
      source: 'Levantamento manual 2025',
    })
    const summaryCall = calls.find((c) => c.path === '/api/v1/analytics/summary')
    expect(summaryCall).toBeDefined()
  })
})

describe('trilha e trabalhos', () => {
  it('selo da cadeia íntegra e filtro pelo identificador', async () => {
    const urls: string[] = []
    stubFetch({
      'GET /api/v1/admin/audit-log/verify': {
        body: { valid: true, entries_checked: 120, first_invalid_id: null },
      },
      'GET /api/v1/admin/audit-log': (request) => {
        urls.push(new URL(request.url).search)
        return {
          body: [
            {
              id: 7,
              at: '2026-12-03T13:00:00Z',
              actor: 'auditor1',
              roles: ['AUDITOR'],
              action: 'FINDING_DECIDED',
              entity_type: 'finding',
              entity_id: 'f-1',
              details: { decision: 'CONFIRM' },
              hash: 'abcdef0123456789',
            },
          ],
        }
      },
    })
    renderRoutes([page('/t', <AuditLogPage />)], '/t', gestor)
    expect(await screen.findByText('Trilha íntegra')).toBeInTheDocument()
    expect(screen.getByText(/120 registros conferidos/)).toBeInTheDocument()
    expect(await screen.findByText('Ocorrência decidida')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Filtrar por f-1' }))
    expect(await screen.findByText(/registros mais recentes do identificador/)).toBeInTheDocument()
    expect(urls.some((u) => u.includes('entity_id=f-1'))).toBe(true)
  })

  it('cadeia quebrada aparece como alerta', async () => {
    stubFetch({
      'GET /api/v1/admin/audit-log/verify': {
        body: { valid: false, entries_checked: 50, first_invalid_id: 42 },
      },
      'GET /api/v1/admin/audit-log': { body: [] },
    })
    renderRoutes([page('/t', <AuditLogPage />)], '/t', gestor)
    expect(await screen.findByText('Trilha adulterada')).toBeInTheDocument()
    expect(screen.getByText(/quebra no registro 42/)).toBeInTheDocument()
  })

  it('reprocessa trabalho morto', async () => {
    const calls = stubFetch({
      'GET /api/v1/admin/jobs/dead': {
        body: [
          {
            id: 9,
            kind: 'DELIVER_NOTIFICATION',
            attempts: 5,
            last_error: 'timeout',
            updated_at: '2026-12-02T10:00:00Z',
          },
        ],
      },
      'POST /api/v1/admin/jobs/9/retry': { body: { id: 9, status: 'PENDING' } },
    })
    renderRoutes([page('/j', <DeadJobsPage />)], '/j', gestor)
    expect(await screen.findByText('Notificação ao hospital')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Reprocessar' }))
    expect(await screen.findByText('Trabalho 9 reenfileirado.')).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/v1/admin/jobs/9/retry')).toBe(true)
  })
})
