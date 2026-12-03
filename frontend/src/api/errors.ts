/**
 * Erros da API no formato RFC 9457 (application/problem+json).
 *
 * A API nunca devolve stack trace nem os valores enviados; a interface mostra só título, detalhe e,
 * na validação, o caminho do campo e a mensagem.
 */
export interface FieldError {
  field: string
  message: string
}

export class ApiError extends Error {
  readonly status: number
  readonly title: string
  readonly detail: string | null
  readonly fieldErrors: FieldError[]

  constructor(
    status: number,
    title: string,
    detail: string | null,
    fieldErrors: FieldError[] = [],
  ) {
    super(detail ? `${title}: ${detail}` : title)
    this.name = 'ApiError'
    this.status = status
    this.title = title
    this.detail = detail
    this.fieldErrors = fieldErrors
  }

  get isClientError(): boolean {
    return this.status >= 400 && this.status < 500
  }
}

const FALLBACK_TITLES: Record<number, string> = {
  400: 'Requisição inválida',
  401: 'Sessão expirada',
  403: 'Acesso negado',
  404: 'Não encontrado',
  409: 'Conflito',
  413: 'Arquivo grande demais',
  422: 'Requisição inválida',
  429: 'Muitas requisições',
}

function fallbackTitle(status: number): string {
  return FALLBACK_TITLES[status] ?? (status >= 500 ? 'Erro no servidor' : 'Erro na requisição')
}

function text(value: unknown): string | null {
  return typeof value === 'string' && value.trim() !== '' ? value : null
}

function fieldErrors(value: unknown): FieldError[] {
  if (!Array.isArray(value)) return []
  return value.flatMap((entry: unknown) => {
    if (typeof entry !== 'object' || entry === null) return []
    const { loc, msg } = entry as { loc?: unknown; msg?: unknown }
    const message = text(msg)
    if (message === null) return []
    const path = Array.isArray(loc) ? loc.filter((p) => p !== 'body').map(String) : []
    return [{ field: path.join('.'), message }]
  })
}

/** Converte o corpo de erro (problem+json ou qualquer outro) num ApiError seguro para exibir. */
export function toApiError(status: number, body: unknown): ApiError {
  if (typeof body === 'object' && body !== null && !Array.isArray(body)) {
    const problem = body as Record<string, unknown>
    return new ApiError(
      status,
      text(problem.title) ?? fallbackTitle(status),
      text(problem.detail),
      fieldErrors(problem.errors),
    )
  }
  return new ApiError(status, fallbackTitle(status), null)
}

export function networkError(): ApiError {
  return new ApiError(0, 'Sem conexão com o servidor', 'Verifique a rede e tente novamente.')
}

/** Texto curto para avisos (toast). */
export function errorMessage(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Algo deu errado. Tente de novo.'
}
