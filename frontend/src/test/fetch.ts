/** Resposta simulada: corpo JSON (ou Blob) e status. */
export interface Fake {
  status?: number
  body?: unknown
}

export type FakeHandler = (request: Request) => Fake | undefined

export interface FetchCall {
  method: string
  path: string
  auth: string | null
  body: unknown
}

/**
 * Troca o fetch global por rotas "MÉTODO /caminho" (o caminho sem a query string).
 * Requisição sem rota responde 404, para o teste falhar de forma visível.
 */
export function stubFetch(routes: Record<string, Fake | FakeHandler>): FetchCall[] {
  const calls: FetchCall[] = []
  vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
    const request = input instanceof Request ? input : new Request(String(input))
    const url = new URL(request.url, 'http://localhost')
    calls.push({
      method: request.method,
      path: url.pathname,
      auth: request.headers.get('Authorization'),
      body: await readBody(request),
    })
    const route = routes[`${request.method} ${url.pathname}`]
    const fake = typeof route === 'function' ? route(request) : route
    if (!fake) {
      return problem(404, 'Não encontrado')
    }
    const status = fake.status ?? 200
    // o Response do Node 22 não lê o Blob do jsdom (sem stream()): passa os bytes
    if (fake.body instanceof Blob)
      return new Response(await fake.body.arrayBuffer(), {
        status,
        headers: { 'Content-Type': fake.body.type },
      })
    if (status >= 400)
      return problem(status, (fake.body as { title?: string } | undefined)?.title ?? 'Erro')
    return new Response(fake.body === undefined ? null : JSON.stringify(fake.body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    })
  })
  return calls
}

/**
 * Corpo enviado: JSON como objeto. Multipart vira só o marcador `{ multipart: true }`: no jsdom,
 * ler um FormData com File trava (o undici não consome o File do jsdom); o teste confere os
 * campos espionando `FormData.prototype.append`.
 */
async function readBody(request: Request): Promise<unknown> {
  if (request.method === 'GET') return undefined
  if (request.headers.get('Content-Type')?.startsWith('multipart/form-data')) {
    return { multipart: true }
  }
  const text = await request.clone().text()
  return text ? (JSON.parse(text) as unknown) : undefined
}

function problem(status: number, title: string): Response {
  return new Response(JSON.stringify({ type: 'about:blank', title, status }), {
    status,
    headers: { 'Content-Type': 'application/problem+json' },
  })
}
