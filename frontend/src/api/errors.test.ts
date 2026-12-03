import { ApiError, networkError, toApiError } from './errors'

describe('toApiError', () => {
  it('usa título e detalhe do problem+json', () => {
    const error = toApiError(409, {
      type: 'about:blank',
      title: 'Conflito de estado',
      status: 409,
      detail: 'a conta não está em revisão',
    })
    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({
      status: 409,
      title: 'Conflito de estado',
      detail: 'a conta não está em revisão',
      isClientError: true,
    })
    expect(error.message).toBe('Conflito de estado: a conta não está em revisão')
  })

  it('traduz os erros de validação em campo e mensagem, sem o prefixo body', () => {
    const error = toApiError(422, {
      title: 'Requisição inválida',
      status: 422,
      errors: [
        { loc: ['body', 'note'], msg: 'String should have at least 10 characters', type: 'x' },
        { loc: ['query', 'limit'], msg: 'Input should be a valid integer' },
        { loc: ['body'], msg: '' },
        'lixo',
      ],
    })
    expect(error.fieldErrors).toEqual([
      { field: 'note', message: 'String should have at least 10 characters' },
      { field: 'query.limit', message: 'Input should be a valid integer' },
    ])
  })

  it.each([
    [403, undefined, 'Acesso negado'],
    [404, 'texto qualquer', 'Não encontrado'],
    [502, null, 'Erro no servidor'],
    [418, [], 'Erro na requisição'],
  ])('sem problem+json usa um título padrão (%i)', (status, body, title) => {
    const error = toApiError(status, body)
    expect(error).toMatchObject({ status, title, detail: null, fieldErrors: [] })
  })

  it('erro 5xx não é erro do cliente; falha de rede tem status 0', () => {
    expect(toApiError(500, { title: 'Erro interno' }).isClientError).toBe(false)
    expect(networkError()).toMatchObject({ status: 0, title: 'Sem conexão com o servidor' })
  })
})
