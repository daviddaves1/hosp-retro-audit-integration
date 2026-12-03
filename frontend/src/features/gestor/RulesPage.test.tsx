import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

import { stubFetch } from '@/test/fetch'
import { KINDS, rule } from '@/test/gestor'
import { auditor, gestor, page, renderRoutes } from '@/test/render'

import { RulesPage } from './RulesPage'

const routes = [page('/regras', <RulesPage />)]

function stub(extra = {}) {
  return stubFetch({
    'GET /api/v1/rules': { body: [rule()] },
    'GET /api/v1/rules/kinds': { body: KINDS },
    'GET /api/v1/admin/contracts': { body: [] },
    ...extra,
  })
}

async function choose(label: RegExp | string, option: string) {
  await userEvent.click(screen.getByLabelText(label))
  await userEvent.click(await screen.findByRole('option', { name: option }))
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('regras', () => {
  it('auditor consulta sem botões de cadastro', async () => {
    stub()
    renderRoutes(routes, '/regras', auditor)
    expect(await screen.findByText('ALTO_CUSTO_JUSTIFICATIVA')).toBeInTheDocument()
    expect(await screen.findByText('Item de alto custo exige justificativa')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Nova regra' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Nova versão/ })).not.toBeInTheDocument()
  })

  it('gestor cria regra pelo formulário gerado do schema', async () => {
    const calls = stub({ 'POST /api/v1/rules': { status: 201, body: rule() } })
    renderRoutes(routes, '/regras', gestor)
    await userEvent.click(await screen.findByRole('button', { name: 'Nova regra' }))
    const dialog = await screen.findByRole('dialog', { name: 'Nova regra' })

    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar regra' }))
    expect(within(dialog).getByText(/Use maiúsculas/)).toBeInTheDocument()
    expect(within(dialog).getByText('Escolha o tipo da regra.')).toBeInTheDocument()

    await userEvent.type(within(dialog).getByLabelText('Código *'), 'opme_cara')
    await userEvent.type(within(dialog).getByLabelText('Nome *'), 'OPME acima de R$ 5 mil')
    await choose('Tipo de regra *', 'Item de alto custo exige justificativa')
    await userEvent.type(within(dialog).getByLabelText('Valor unitário mínimo (R$) *'), '5.000,00')
    await userEvent.click(within(dialog).getByLabelText('OPME'))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar regra' }))

    expect(await screen.findByText('Regra OPME_CARA criada.')).toBeInTheDocument()
    expect(calls.find((c) => c.method === 'POST')?.body).toMatchObject({
      code: 'OPME_CARA',
      scope: 'OPERATOR',
      contract_code: null,
      name: 'OPME acima de R$ 5 mil',
      kind: 'HIGH_COST_ITEM',
      params: { min_unit_price: '5000.00', categories: ['OPME'] },
      severity: 'NON_FATAL',
      glosa_type: 'ADMINISTRATIVA',
      valid_to: null,
    })
  }, 15_000) // digita muitos campos: sob carga (suíte inteira em paralelo) passa dos 5 s padrão

  it('ASSISTENCIAL nunca pode ser FATAL', async () => {
    stub()
    renderRoutes(routes, '/regras', gestor)
    await userEvent.click(await screen.findByRole('button', { name: 'Nova regra' }))
    const dialog = await screen.findByRole('dialog', { name: 'Nova regra' })
    await choose('Severidade', 'Fatal')
    await choose('Tipo de glosa', 'Assistencial')
    // escolher ASSISTENCIAL rebaixa a severidade e trava a opção Fatal
    expect(within(dialog).getByLabelText('Severidade')).toHaveTextContent('Não fatal')
    await userEvent.click(within(dialog).getByLabelText('Severidade'))
    expect(await screen.findByRole('option', { name: 'Fatal' })).toHaveAttribute(
      'aria-disabled',
      'true',
    )
    expect(within(dialog).getByText(/Regra assistencial nunca é fatal/)).toBeInTheDocument()
  })

  it('nova versão parte dos parâmetros atuais e vai para /versions', async () => {
    const calls = stub({
      'POST /api/v1/rules/r-1/versions': { body: rule({ version: 2 }) },
    })
    renderRoutes(routes, '/regras', gestor)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Nova versão de ALTO_CUSTO_JUSTIFICATIVA' }),
    )
    const dialog = await screen.findByRole('dialog', {
      name: 'Nova versão de ALTO_CUSTO_JUSTIFICATIVA',
    })
    const price = within(dialog).getByLabelText('Valor unitário mínimo (R$) *')
    expect(price).toHaveValue('150.00')
    await userEvent.clear(price)
    await userEvent.type(price, '200')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Publicar versão' }))
    expect(
      await screen.findByText('Nova versão de ALTO_CUSTO_JUSTIFICATIVA publicada.'),
    ).toBeInTheDocument()
    const post = calls.find((c) => c.method === 'POST')
    expect(post?.path).toBe('/api/v1/rules/r-1/versions')
    expect(post?.body).toMatchObject({
      kind: 'HIGH_COST_ITEM',
      params: { min_unit_price: '200', categories: ['OPME', 'MATERIAL'] },
      glosa_type: 'ASSISTENCIAL',
      severity: 'NON_FATAL',
    })
    expect(post?.body).not.toHaveProperty('code')
  })

  it('desativar pede confirmação', async () => {
    const calls = stub({ 'POST /api/v1/rules/r-1/deactivate': { body: rule({ active: false }) } })
    renderRoutes(routes, '/regras', gestor)
    await userEvent.click(
      await screen.findByRole('button', { name: 'Desativar ALTO_CUSTO_JUSTIFICATIVA' }),
    )
    await userEvent.click(
      within(await screen.findByRole('alertdialog')).getByRole('button', { name: 'Desativar' }),
    )
    expect(
      await screen.findByText('Regra ALTO_CUSTO_JUSTIFICATIVA desativada.'),
    ).toBeInTheDocument()
    expect(calls.some((c) => c.path === '/api/v1/rules/r-1/deactivate')).toBe(true)
  })
})
