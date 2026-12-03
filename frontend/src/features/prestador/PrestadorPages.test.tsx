import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { routes } from '@/app/routes'
import { stubFetch } from '@/test/fetch'
import {
  consolidated,
  faturista,
  notifiedGlosa,
  PROVIDER_ACCOUNT_ID,
  providerAccount,
} from '@/test/prestador'
import { renderRoutes } from '@/test/render'

const ACCOUNT_PATH = `/api/v1/provider/accounts/${PROVIDER_ACCOUNT_ID}`
const DETAIL = `/prestador/contas/${PROVIDER_ACCOUNT_ID}`

afterEach(() => {
  vi.restoreAllMocks()
})

describe('lista de contas do hospital', () => {
  it('destaca a conta com glosa a responder e filtra pela situação', async () => {
    const queries: string[] = []
    stubFetch({
      'GET /api/v1/provider/accounts': (request) => {
        queries.push(new URL(request.url).search)
        return {
          body: [
            providerAccount(),
            providerAccount({
              id: 'outra',
              external_id: 'CONTA-TESTE-002',
              status: 'FINALIZED',
              glosas: [],
            }),
          ],
        }
      },
    })
    renderRoutes(routes, '/prestador/contas', faturista)
    expect(await screen.findByText('1 glosa a responder')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Abrir a conta CONTA-TESTE-001' })).toHaveTextContent(
      'Responder',
    )
    expect(screen.getByRole('link', { name: 'Abrir a conta CONTA-TESTE-002' })).toHaveAttribute(
      'href',
      '/prestador/contas/outra',
    )

    await userEvent.click(screen.getByRole('combobox', { name: 'Situação' }))
    await userEvent.click(await screen.findByRole('option', { name: 'Finalizada' }))
    await vi.waitFor(() => {
      expect(queries.some((q) => q.includes('status=FINALIZED'))).toBe(true)
    })
  })
})

describe('detalhe da conta', () => {
  it('aceita a glosa depois de confirmar', async () => {
    const calls = stubFetch({
      [`GET ${ACCOUNT_PATH}`]: { body: providerAccount() },
      'POST /api/v1/provider/glosas/g-10/accept': {
        body: notifiedGlosa({ status: 'ACCEPTED' }),
      },
    })
    renderRoutes(routes, DETAIL, faturista)
    expect(await screen.findByText('1 glosa espera a sua resposta')).toBeInTheDocument()
    expect(screen.getByText('Item · 70000001 · Stent farmacológico')).toBeInTheDocument()

    await userEvent.click(
      screen.getByRole('button', { name: /^Aceitar a glosa de R\$\s4\.350,00$/ }),
    )
    const confirm = await screen.findByRole('alertdialog')
    await userEvent.click(within(confirm).getByRole('button', { name: 'Aceitar glosa' }))
    expect(await screen.findByText('Glosa de R$ 4.350,00 aceita.')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST' && c.path.endsWith('/g-10/accept'))).toBe(true)
  })

  it('contesta com argumento e anexos em multipart, conferindo os arquivos antes', async () => {
    const calls = stubFetch({
      [`GET ${ACCOUNT_PATH}`]: { body: providerAccount() },
      'POST /api/v1/provider/glosas/g-10/contest': {
        body: notifiedGlosa({ status: 'CONTESTED' }),
      },
    })
    // campos do multipart, lidos na montagem do FormData (o spy deixa a chamada seguir)
    const append = vi.spyOn(FormData.prototype, 'append')
    renderRoutes(routes, DETAIL, faturista)
    await userEvent.click(
      await screen.findByRole('button', { name: /^Contestar a glosa de R\$\s4\.350,00$/ }),
    )
    const dialog = await screen.findByRole('dialog', { name: /^Contestar a glosa/ })

    // argumento curto e arquivo de tipo não aceito: nada é enviado
    await userEvent.type(within(dialog).getByLabelText('Argumento'), 'curto')
    const input = within(dialog).getByLabelText('Anexos')
    // no seletor de arquivos o usuário pode escolher "Todos os arquivos", ignorando o accept
    const anyFile = userEvent.setup({ applyAccept: false })
    await anyFile.upload(input, new File(['x'], 'planilha.xlsx'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enviar contestação' }))
    expect(within(dialog).getByText(/pelo menos 10 caracteres/)).toBeInTheDocument()
    expect(within(dialog).getByText('planilha.xlsx: envie PDF, PNG ou JPEG.')).toBeInTheDocument()
    expect(calls.some((c) => c.method === 'POST')).toBe(false)

    await userEvent.click(within(dialog).getByRole('button', { name: 'Remover planilha.xlsx' }))
    await userEvent.upload(input, [
      new File(['%PDF-1.7'], 'laudo.pdf', { type: 'application/pdf' }),
      new File(['png'], 'exame.png', { type: 'image/png' }),
    ])
    expect(within(dialog).getByRole('list', { name: 'Anexos escolhidos' })).toHaveTextContent(
      'laudo.pdf',
    )
    await userEvent.type(
      within(dialog).getByLabelText('Argumento'),
      ': indicação clínica de stent farmacológico conforme laudo anexo.',
    )
    await userEvent.click(within(dialog).getByRole('button', { name: 'Enviar contestação' }))
    expect(await screen.findByText('Glosa de R$ 4.350,00 contestada.')).toBeInTheDocument()

    const post = calls.find((c) => c.method === 'POST')
    expect(post?.path).toBe('/api/v1/provider/glosas/g-10/contest')
    expect(post?.body).toEqual({ multipart: true })
    const appended = append.mock.calls.map(([name, value, filename]) => [
      name,
      typeof value === 'string' ? value : filename,
    ])
    expect(appended).toEqual([
      ['argument', 'curto: indicação clínica de stent farmacológico conforme laudo anexo.'],
      ['files', 'laudo.pdf'],
      ['files', 'exame.png'],
    ])
  })

  it('mostra a resposta da auditoria e não deixa responder de novo', async () => {
    stubFetch({
      [`GET ${ACCOUNT_PATH}`]: {
        body: providerAccount({
          status: 'CONTESTED',
          glosas: [
            notifiedGlosa({
              status: 'MAINTAINED',
              contestations: [
                {
                  id: 'c-1',
                  argument: 'Indicação clínica conforme laudo.',
                  created_by: 'faturista1',
                  created_at: '2026-11-25T12:00:00Z',
                  reply: 'O laudo não justifica o item mais caro.',
                  decision: 'MAINTAIN',
                  replied_by: 'auditor1',
                  replied_at: '2026-11-26T12:00:00Z',
                },
              ],
            }),
          ],
        }),
      },
    })
    renderRoutes(routes, DETAIL, faturista)
    expect(await screen.findByText('O laudo não justifica o item mais caro.')).toBeInTheDocument()
    expect(screen.getByText(/Glosa mantida pela auditoria/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Contestar/ })).not.toBeInTheDocument()
    expect(screen.queryByText(/espera a sua resposta/)).not.toBeInTheDocument()
  })

  it('conta finalizada mostra o resultado e exporta CSV', async () => {
    stubFetch({
      [`GET ${ACCOUNT_PATH}`]: {
        body: providerAccount({
          status: 'FINALIZED',
          glosas: [notifiedGlosa({ status: 'ACCEPTED' })],
        }),
      },
      [`GET ${ACCOUNT_PATH}/result`]: { body: consolidated() },
    })
    const created: Blob[] = []
    URL.createObjectURL = vi.fn((blob: Blob) => {
      created.push(blob)
      return 'blob:teste'
    })
    const revoke = vi.fn()
    URL.revokeObjectURL = revoke
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)

    renderRoutes(routes, DETAIL, faturista)
    expect(await screen.findByText('Resultado consolidado')).toBeInTheDocument()
    expect(await screen.findByText('R$ 8.150,00')).toBeInTheDocument()

    await userEvent.click(screen.getByRole('button', { name: 'CSV' }))
    expect(click).toHaveBeenCalledOnce()
    expect(created[0]?.type).toBe('text/csv;charset=utf-8')
    expect(await created[0]?.text()).toContain('i-10,1,70000001,OPME,5000.00,4350.00,650.00,true')
    expect(revoke).toHaveBeenCalledWith('blob:teste')
  })

  it('conta paga mostra o prazo sem o aviso de vencido', async () => {
    stubFetch({
      [`GET ${ACCOUNT_PATH}`]: {
        body: providerAccount({ status: 'PAID', glosas: [], payment_deadline: '2026-01-10' }),
      },
      [`GET ${ACCOUNT_PATH}/result`]: { body: consolidated({ status: 'PAID' }) },
    })
    renderRoutes(routes, DETAIL, faturista)
    expect(await screen.findByText('10/01/2026')).toBeInTheDocument()
    expect(screen.queryByText(/Vencido/)).not.toBeInTheDocument()
  })

  it('conta rejeitada mostra os motivos', async () => {
    stubFetch({
      [`GET ${ACCOUNT_PATH}`]: {
        body: providerAccount({
          status: 'REJECTED',
          glosas: [],
          rejection_reasons: ['carteirinha não encontrada na base da operadora'],
        }),
      },
    })
    renderRoutes(routes, DETAIL, faturista)
    expect(await screen.findByText('Conta rejeitada na entrada')).toBeInTheDocument()
    expect(screen.getByText('carteirinha não encontrada na base da operadora')).toBeInTheDocument()
  })
})

describe('notificações', () => {
  it('lista as não lidas, marca como lida e mostra todas', async () => {
    const queries: string[] = []
    const calls = stubFetch({
      'GET /api/v1/provider/notifications': (request) => {
        queries.push(new URL(request.url).search)
        return {
          body: [
            {
              id: 'n-1',
              event: 'GLOSAS_NOTIFIED',
              account_id: PROVIDER_ACCOUNT_ID,
              external_id: 'CONTA-TESTE-001',
              status: 'AWAITING_PROVIDER',
              at: '2026-12-01T12:00:00Z',
            },
          ],
        }
      },
      'POST /api/v1/provider/notifications/n-1/ack': { status: 204 },
    })
    renderRoutes(routes, '/prestador/notificacoes', faturista)
    expect(await screen.findByText('Glosas para responder')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'CONTA-TESTE-001' })).toHaveAttribute('href', DETAIL)

    await userEvent.click(
      screen.getByRole('button', {
        name: 'Marcar como lida: Glosas para responder, conta CONTA-TESTE-001',
      }),
    )
    await vi.waitFor(() => {
      expect(calls.some((c) => c.path === '/api/v1/provider/notifications/n-1/ack')).toBe(true)
    })

    await userEvent.click(screen.getByRole('radio', { name: 'Todas' }))
    await vi.waitFor(() => {
      expect(queries.some((q) => q.includes('pending_only=false'))).toBe(true)
    })
    expect(screen.queryByRole('button', { name: /^Marcar como lida/ })).not.toBeInTheDocument()
  })
})
