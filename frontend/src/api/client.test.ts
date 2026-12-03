import type { MiddlewareCallbackParams } from 'openapi-fetch'

import { authMiddleware, setAuthHandlers, unwrap } from './client'
import { ApiError } from './errors'

function params(request: Request): MiddlewareCallbackParams {
  return { request, schemaPath: '/x', params: {}, id: '1', options: {} } as MiddlewareCallbackParams
}

describe('authMiddleware', () => {
  it('envia o token da memória como Bearer', async () => {
    setAuthHandlers({ getAccessToken: () => Promise.resolve('tok-123'), onUnauthorized: vi.fn() })
    const request = await authMiddleware.onRequest?.(
      params(new Request('http://x/api/v1/audit/queue')),
    )
    expect((request as Request).headers.get('Authorization')).toBe('Bearer tok-123')
  })

  it('sem token não envia Authorization', async () => {
    setAuthHandlers({ getAccessToken: () => Promise.resolve(undefined), onUnauthorized: vi.fn() })
    const request = await authMiddleware.onRequest?.(params(new Request('http://x/api')))
    expect((request as Request).headers.has('Authorization')).toBe(false)
  })

  it('avisa a autenticação só num 401', async () => {
    const onUnauthorized = vi.fn()
    setAuthHandlers({ getAccessToken: () => Promise.resolve(undefined), onUnauthorized })
    const req = new Request('http://x/api')
    await authMiddleware.onResponse?.({
      ...params(req),
      response: new Response(null, { status: 403 }),
    })
    expect(onUnauthorized).not.toHaveBeenCalled()
    await authMiddleware.onResponse?.({
      ...params(req),
      response: new Response(null, { status: 401 }),
    })
    expect(onUnauthorized).toHaveBeenCalledOnce()
  })
})

describe('unwrap', () => {
  it('devolve os dados quando a resposta é de sucesso', async () => {
    const data = await unwrap(Promise.resolve({ data: [1, 2], response: new Response(null) }))
    expect(data).toEqual([1, 2])
  })

  it('lança ApiError com o problem+json', async () => {
    const result = unwrap(
      Promise.resolve({
        error: { title: 'Acesso negado', status: 403, detail: 'conta de outro auditor' },
        response: new Response(null, { status: 403 }),
      }),
    )
    await expect(result).rejects.toMatchObject({ status: 403, detail: 'conta de outro auditor' })
  })

  it('falha de rede vira ApiError de status 0', async () => {
    await expect(unwrap(Promise.reject(new TypeError('Failed to fetch')))).rejects.toBeInstanceOf(
      ApiError,
    )
    await expect(unwrap(Promise.reject(new TypeError('x')))).rejects.toMatchObject({ status: 0 })
  })
})
