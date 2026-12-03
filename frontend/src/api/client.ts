import createClient, { type Middleware } from 'openapi-fetch'

import { ApiError, networkError, toApiError } from './errors'
import type { paths } from './schema'

export interface AuthHandlers {
  getAccessToken: () => Promise<string | undefined>
  onUnauthorized: () => void
}

let handlers: AuthHandlers = {
  getAccessToken: () => Promise.resolve(undefined),
  onUnauthorized: () => undefined,
}

/** O AuthProvider registra aqui como obter o token (em memória) e o que fazer num 401. */
export function setAuthHandlers(next: AuthHandlers): void {
  handlers = next
}

export const authMiddleware: Middleware = {
  async onRequest({ request }) {
    const token = await handlers.getAccessToken()
    if (token) request.headers.set('Authorization', `Bearer ${token}`)
    return request
  },
  onResponse({ response }) {
    if (response.status === 401) handlers.onUnauthorized()
    return undefined
  },
}

/**
 * Cliente único da API, tipado pelo openapi.json. A API fica na mesma origem da página
 * (o gateway em produção, o proxy do Vite em dev); a origem explícita vale também nos testes.
 */
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Resolvido a cada chamada (e não na criação do cliente), para os testes poderem simular o fetch.
  fetch: (request) => globalThis.fetch(request),
})
api.use(authMiddleware)

type Result<T> =
  | { data: T; error?: never; response: Response }
  | { data?: never; error: unknown; response: Response }

/**
 * Devolve os dados ou lança ApiError (problem+json). Uso:
 * `const queue = await unwrap(api.GET('/api/v1/audit/queue'))`
 */
export async function unwrap<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>
  try {
    result = await request
  } catch (error) {
    if (error instanceof ApiError) throw error
    throw networkError()
  }
  if (result.error !== undefined || !result.response.ok) {
    throw toApiError(result.response.status, result.error)
  }
  return result.data as T
}
