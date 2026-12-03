import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { setAuthHandlers } from '@/api/client'
import { stubFetch, type Fake, type FakeHandler } from '@/test/fetch'
import { ACCOUNT_ID, account, contestedGlosa, finding } from '@/test/contas'
import { page, renderRoutes } from '@/test/render'

import { AccountPage } from './AccountPage'
import { downloadDocument } from './api'

const ACCOUNT_PATH = `/api/v1/audit/accounts/${ACCOUNT_ID}`
const routes = [
  page('/auditoria/contas/:accountId', <AccountPage />),
  page('/auditoria/fila', <p>fila</p>),
]

function open(detail: Fake | FakeHandler, extra: Record<string, Fake | FakeHandler> = {}) {
  const calls = stubFetch({ [`GET ${ACCOUNT_PATH}`]: detail, ...extra })
  const rendered = renderRoutes(routes, `/auditoria/contas/${ACCOUNT_ID}`)
  return { calls, ...rendered }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('mesa da conta', () => {
  it('separa sugestões da IA e regras fatais, com a evidência', async () => {
    open({ body: account() })
    const ai = await screen.findByRole('region', { name: 'Sugestões da IA' })
    expect(within(ai).getByText('AI_COST_ALTERNATIVE')).toBeInTheDocument()
    expect(within(ai).getByText('Preço de referência')).toBeInTheDocument()
    const fatal = screen.getByRole('region', { name: 'Regras fatais' })
    expect(within(fatal).getByText('GUIA_VENCIDA')).toBeInTheDocument()
    expect(within(fatal).queryByRole('button', { name: 'Confirmar' })).not.toBeInTheDocument()
    expect(within(fatal).getByText('Decidida por sistema')).toBeInTheDocument()
    expect(screen.getByText('1 sugestão da IA')).toBeInTheDocument()
    expect(screen.getByText('Com você')).toBeInTheDocument()
    expect(within(ai).getByText(/Hemodinâmica · fase intraoperatória/)).toBeInTheDocument()
  })

  it('itens mostram o setor e a fase da cirurgia', async () => {
    open({ body: account() })
    await userEvent.click(await screen.findByRole('tab', { name: /Itens/ }))
    const row = (await screen.findByText('Stent farmacológico')).closest('tr')
    expect(row).toHaveTextContent('Hemodinâmica')
    expect(row).toHaveTextContent('Intraoperatória')
  })

  it('não conclui a revisão com ocorrência aberta e explica o porquê', async () => {
    open({ body: account() })
    expect(await screen.findByRole('button', { name: 'Concluir revisão' })).toBeDisabled()
    expect(screen.getByText('Falta decidir 1 ocorrência.')).toBeInTheDocument()
  })

  it('confirmar exige justificativa e manda só o que mudou', async () => {
    const { calls } = open(
      { body: account() },
      { 'POST /api/v1/audit/findings/f-1/decision': { body: {} } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Confirmar' }))
    const dialog = await screen.findByRole('dialog', { name: 'Confirmar ocorrência' })
    await userEvent.type(within(dialog).getByLabelText('Justificativa'), 'curto')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirmar e glosar' }))
    expect(
      within(dialog).getByText('Escreva a justificativa com pelo menos 10 caracteres.'),
    ).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)

    await userEvent.type(within(dialog).getByLabelText('Justificativa'), ': sem laudo de stent')
    const amount = within(dialog).getByLabelText('Valor da glosa (R$)')
    await userEvent.clear(amount)
    await userEvent.type(amount, '4.000,00')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirmar e glosar' }))
    expect(await screen.findByText(/Ocorrência confirmada/)).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.path).toBe('/api/v1/audit/findings/f-1/decision')
    expect(post?.body).toEqual({
      decision: 'CONFIRM',
      note: 'curto: sem laudo de stent',
      amount: '4000.00',
    })
  })

  it('justificativa longa: o diálogo rola e mantém título e botões alcançáveis', async () => {
    const { calls } = open(
      { body: account() },
      { 'POST /api/v1/audit/findings/f-1/decision': { body: {} } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Confirmar' }))
    const dialog = await screen.findByRole('dialog', { name: 'Confirmar ocorrência' })
    // sem altura máxima, o diálogo centralizado passava da tela e cortava título e botões
    expect(dialog).toHaveClass('max-h-[calc(100dvh-2rem)]', 'overflow-y-auto')
    const note = within(dialog).getByLabelText('Justificativa')
    expect(note).toHaveClass('max-h-60', 'overflow-y-auto')

    const longo = 'custo pós-operatório acima da mediana, conferido na evolução clínica. '.repeat(
      12,
    )
    await userEvent.click(note)
    await userEvent.paste(longo)
    expect(note).toHaveValue(longo)
    await userEvent.click(within(dialog).getByRole('button', { name: 'Confirmar e glosar' }))
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
        decision: 'CONFIRM',
        note: longo.trim(),
      })
    })
  })

  it('descartar não pede valor', async () => {
    const { calls } = open(
      { body: account() },
      { 'POST /api/v1/audit/findings/f-1/decision': { body: {} } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Descartar' }))
    const dialog = await screen.findByRole('dialog', { name: 'Descartar ocorrência' })
    expect(within(dialog).queryByLabelText('Valor da glosa (R$)')).not.toBeInTheDocument()
    await userEvent.type(within(dialog).getByLabelText('Justificativa'), 'laudo confere com o item')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Descartar' }))
    expect(await screen.findByText('Ocorrência descartada.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      decision: 'DISMISS',
      note: 'laudo confere com o item',
    })
  })

  it('conclui a revisão quando tudo está decidido', async () => {
    const { calls } = open(
      { body: account({ findings: [finding({ status: 'DISMISSED' })] }) },
      { [`POST ${ACCOUNT_PATH}/complete-review`]: { body: {} } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Concluir revisão' }))
    const dialog = await screen.findByRole('alertdialog')
    expect(within(dialog).getByText('Sem glosas, a conta será finalizada.')).toBeInTheDocument()
    await userEvent.click(within(dialog).getByRole('button', { name: 'Concluir' }))
    expect(await screen.findByText('Revisão concluída.')).toBeInTheDocument()
    expect(calls.some((c) => c.path === `${ACCOUNT_PATH}/complete-review`)).toBe(true)
  })

  it('devolver à fila volta para a fila', async () => {
    const { router } = open({ body: account() }, { [`POST ${ACCOUNT_PATH}/release`]: { body: {} } })
    await userEvent.click(await screen.findByRole('button', { name: 'Devolver à fila' }))
    await userEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Devolver' }),
    )
    expect(await screen.findByText('fila')).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/auditoria/fila')
  })

  it('conta já revisada: sem ações de revisão e atendimento por extenso', async () => {
    open({ body: account({ status: 'AWAITING_PROVIDER', findings: [] }) })
    expect(await screen.findByText('Internação · APARTAMENTO')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Concluir revisão' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Devolver à fila' })).not.toBeInTheDocument()
  })

  it('conta de outro auditor: sem botões de decisão', async () => {
    open({ body: account({ assigned_auditor: 'auditor2' }) })
    expect(await screen.findByText('Com auditor2')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Confirmar' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Concluir revisão' })).not.toBeInTheDocument()
  })

  it('403: oferece assumir a conta ali mesmo', async () => {
    let assigned = false
    const { calls } = open(
      () => (assigned ? { body: account() } : { status: 403, body: { title: 'Acesso negado' } }),
      {
        [`POST ${ACCOUNT_PATH}/claim`]: () => {
          assigned = true
          return { body: {} }
        },
      },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Assumir a conta' }))
    expect(await screen.findByText('Com você')).toBeInTheDocument()
    expect(calls.filter((c) => c.path === ACCOUNT_PATH)).toHaveLength(2)
  })

  it('404 mostra o erro da API', async () => {
    open({ status: 404, body: { title: 'Conta não encontrada' } })
    expect(await screen.findByText('Conta não encontrada')).toBeInTheDocument()
  })
})

describe('contestações', () => {
  const contested = (overrides = {}) =>
    account({
      status: 'CONTESTED',
      findings: [finding({ status: 'CONFIRMED', decided_by: 'auditor1' })],
      glosas: [contestedGlosa()],
      ...overrides,
    })

  it('abre na aba de contestações, com o argumento do hospital', async () => {
    open({ body: contested() })
    expect(await screen.findByRole('tab', { name: /Contestações \(1 aberta\)/ })).toHaveAttribute(
      'aria-selected',
      'true',
    )
    expect(screen.getByText(/Paciente com indicação de stent/)).toBeInTheDocument()
    expect(screen.getByText(/O hospital contestou 1 glosa/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Concluir revisão' })).not.toBeInTheDocument()
  })

  it('manter a glosa exige resposta e envia a decisão', async () => {
    const { calls } = open(
      { body: contested() },
      { 'POST /api/v1/audit/glosas/g-1/reply': { body: contestedGlosa({ status: 'MAINTAINED' }) } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Manter glosa' }))
    const dialog = await screen.findByRole('dialog', { name: 'Manter a glosa' })
    await userEvent.click(within(dialog).getByRole('button', { name: 'Manter glosa' }))
    expect(
      within(dialog).getByText('Escreva a resposta com pelo menos 10 caracteres.'),
    ).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)

    await userEvent.type(
      within(dialog).getByLabelText('Resposta ao hospital'),
      'Laudo não indica stent farmacológico.',
    )
    await userEvent.click(within(dialog).getByRole('button', { name: 'Manter glosa' }))
    expect(await screen.findByText(/Glosa de .*4\.350,00 mantida/)).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toEqual({
      decision: 'MAINTAIN',
      reply: 'Laudo não indica stent farmacológico.',
    })
  })

  it('reverter usa a decisão REVERSE', async () => {
    const { calls } = open(
      { body: contested() },
      { 'POST /api/v1/audit/glosas/g-1/reply': { body: contestedGlosa({ status: 'REVERSED' }) } },
    )
    await userEvent.click(await screen.findByRole('button', { name: 'Reverter glosa' }))
    const dialog = await screen.findByRole('dialog', { name: 'Reverter a glosa' })
    await userEvent.type(
      within(dialog).getByLabelText('Resposta ao hospital'),
      'Laudo anexo justifica o stent.',
    )
    await userEvent.click(within(dialog).getByRole('button', { name: 'Reverter glosa' }))
    expect(await screen.findByText(/revertida/)).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({ decision: 'REVERSE' })
  })

  it('contestação respondida mostra a resposta e não oferece botões', async () => {
    const answered = contestedGlosa({ status: 'MAINTAINED' })
    const [first] = answered.contestations
    if (!first) throw new Error('contestação')
    answered.contestations = [
      {
        ...first,
        reply: 'Mantida após revisão do laudo.',
        decision: 'MAINTAIN',
        replied_by: 'auditor1',
        replied_at: '2026-11-26T12:00:00Z',
      },
    ]
    open({ body: account({ status: 'FINALIZED', glosas: [answered] }) })
    await userEvent.click(await screen.findByRole('tab', { name: /Contestações \(1\)/ }))
    expect(await screen.findByText('Mantida após revisão do laudo.')).toBeInTheDocument()
    expect(screen.getByText(/Glosa mantida por auditor1/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Manter glosa' })).not.toBeInTheDocument()
  })

  it('conta contestada de outro auditor: só leitura', async () => {
    open({ body: contested({ assigned_auditor: 'auditor2' }) })
    expect(await screen.findByText(/Assuma a conta para responder/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Manter glosa' })).not.toBeInTheDocument()
  })
})

describe('glosa manual', () => {
  it('valida valor, tipo e motivo antes de enviar', async () => {
    const { calls } = open({ body: account() })
    await userEvent.click(await screen.findByRole('tab', { name: /Glosas/ }))
    await userEvent.click(await screen.findByRole('button', { name: 'Glosa manual' }))
    const dialog = await screen.findByRole('dialog', { name: 'Nova glosa manual' })
    await userEvent.type(within(dialog).getByLabelText('Valor (R$)'), '0')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar glosa' }))
    expect(within(dialog).getByText('Informe um valor maior que zero.')).toBeInTheDocument()
    expect(within(dialog).getByText('Escolha o tipo da glosa.')).toBeInTheDocument()
    expect(
      within(dialog).getByText('Escreva o motivo com pelo menos 10 caracteres.'),
    ).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)
  })
})

describe('download de anexo', () => {
  it('baixa com o token, sem link direto para a API', async () => {
    setAuthHandlers({ getAccessToken: () => Promise.resolve('tok-1'), onUnauthorized: vi.fn() })
    const calls = stubFetch({
      [`GET ${ACCOUNT_PATH}/documents/d-1`]: { body: new Blob(['%PDF-1.7']) },
    })
    const createObjectURL = vi.fn(() => 'blob:anexo')
    const revokeObjectURL = vi.fn()
    Object.assign(URL, { createObjectURL, revokeObjectURL })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    await downloadDocument(ACCOUNT_ID, 'd-1', 'laudo.pdf')

    expect(calls[0]?.auth).toBe('Bearer tok-1')
    // o Blob pode vir do Node ou do jsdom, conforme a versão: confere pelos bytes
    expect(createObjectURL).toHaveBeenCalledWith(expect.objectContaining({ size: 8 }))
    expect(click).toHaveBeenCalledOnce()
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:anexo')
    setAuthHandlers({ getAccessToken: () => Promise.resolve(undefined), onUnauthorized: vi.fn() })
  })

  it('erro da API vira ApiError', async () => {
    stubFetch({ [`GET ${ACCOUNT_PATH}/documents/d-1`]: { status: 404, body: { title: 'Anexo' } } })
    await expect(downloadDocument(ACCOUNT_ID, 'd-1', 'x.pdf')).rejects.toMatchObject({
      status: 404,
    })
  })
})
