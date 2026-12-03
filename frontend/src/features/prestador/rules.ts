import type { AccountStatus, Glosa, ProviderAccount } from '@/api/types'

/** Notificação como a API monta (audit/workflow.py::notify): sem dado pessoal. */
export interface ProviderNotification {
  id: string
  event: string
  account_id: string
  external_id: string
  status: AccountStatus
  at: string
}

export const NOTIFICATION_EVENT: Record<string, string> = {
  GLOSAS_NOTIFIED: 'Glosas para responder',
  CONTESTATION_REPLIED: 'Contestação respondida',
  ACCOUNT_FINALIZED: 'Conta finalizada',
}

/** Situações em que a API entrega o resultado consolidado (audit/provider_api.py). */
export const RESULT_STATUSES: readonly AccountStatus[] = [
  'FINALIZED',
  'XML_CONFERRED',
  'XML_DIVERGENT',
  'PAID',
]

export function hasResult(account: ProviderAccount): boolean {
  return RESULT_STATUSES.includes(account.status)
}

/** O hospital responde (aceita ou contesta) glosa notificada de conta que espera por ele. */
export function canRespond(account: ProviderAccount, glosa: Glosa): boolean {
  return (
    (account.status === 'AWAITING_PROVIDER' || account.status === 'CONTESTED') &&
    glosa.status === 'NOTIFIED'
  )
}

export function pendingGlosas(account: ProviderAccount): Glosa[] {
  return account.glosas.filter((g) => canRespond(account, g))
}

/** Valor glosado que vale: revertida não conta. */
export function glosaTotal(account: ProviderAccount): number {
  return account.glosas
    .filter((g) => g.status !== 'REVERSED')
    .reduce((sum, g) => sum + Number(g.amount), 0)
}

export function providerAccountPath(accountId: string): string {
  return `/prestador/contas/${accountId}`
}

// Limites da contestação (audit/service.py::contest_glosa e config.max_attachment_bytes).
export const MIN_ARGUMENT = 10
export const MAX_ARGUMENT = 4000
export const MAX_FILES = 5
export const MAX_FILE_BYTES = 10 * 1024 * 1024
export const ACCEPTED_FILES = '.pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg'

const ACCEPTED_EXTENSION = /\.(pdf|png|jpe?g)$/i

/**
 * Confere os anexos antes de enviar. A API confere de novo pelo conteúdo do arquivo (assinatura),
 * então aqui é só para o faturista não esperar o envio para descobrir o problema.
 */
export function fileErrors(files: readonly File[]): string[] {
  const errors: string[] = []
  if (files.length > MAX_FILES) errors.push(`No máximo ${MAX_FILES} anexos por contestação.`)
  for (const file of files) {
    if (file.size === 0) errors.push(`${file.name}: arquivo vazio.`)
    else if (file.size > MAX_FILE_BYTES)
      errors.push(`${file.name}: maior que ${MAX_FILE_BYTES / (1024 * 1024)} MB.`)
    if (!ACCEPTED_EXTENSION.test(file.name)) errors.push(`${file.name}: envie PDF, PNG ou JPEG.`)
  }
  return errors
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`
}
