import { ApiError } from './errors'
import { shouldRetry } from './query'

describe('shouldRetry', () => {
  it('não repete erro do cliente (4xx)', () => {
    expect(shouldRetry(0, new ApiError(403, 'Acesso negado', null))).toBe(false)
    expect(shouldRetry(0, new ApiError(409, 'Conflito', null))).toBe(false)
  })

  it('repete erro do servidor e de rede até duas vezes', () => {
    expect(shouldRetry(0, new ApiError(503, 'Erro no servidor', null))).toBe(true)
    expect(shouldRetry(1, new ApiError(0, 'Sem conexão', null))).toBe(true)
    expect(shouldRetry(2, new ApiError(500, 'Erro interno', null))).toBe(false)
  })
})
