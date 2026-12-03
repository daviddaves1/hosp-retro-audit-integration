import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/api/client'
import { ApiError, toApiError } from '@/api/errors'
import type { ContestationReplyIn, FindingDecisionIn, ManualGlosaIn } from '@/api/types'

export const auditorKeys = {
  all: ['auditor'] as const,
  queue: (mine: boolean) => ['auditor', 'queue', { mine }] as const,
  alerts: ['auditor', 'alerts'] as const,
  account: (id: string) => ['auditor', 'account', id] as const,
}

export const DEADLINE_WARNING_DAYS = 3
export const QUEUE_PAGE_SIZE = 100

export function useQueue(mine: boolean) {
  return useQuery({
    queryKey: auditorKeys.queue(mine),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/audit/queue', { params: { query: { mine, limit: QUEUE_PAGE_SIZE } } }),
      ),
  })
}

export function useAlerts() {
  return useQuery({
    queryKey: auditorKeys.alerts,
    queryFn: () => unwrap(api.GET('/api/v1/audit/alerts')),
  })
}

export function useAccount(accountId: string) {
  return useQuery({
    queryKey: auditorKeys.account(accountId),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/audit/accounts/{account_id}', {
          params: { path: { account_id: accountId } },
        }),
      ),
  })
}

/** Depois de qualquer ação na conta, a fila e o detalhe são recarregados. */
function useInvalidateAccount(accountId: string) {
  const client = useQueryClient()
  return () =>
    Promise.all([
      client.invalidateQueries({ queryKey: auditorKeys.account(accountId) }),
      client.invalidateQueries({ queryKey: ['auditor', 'queue'] }),
    ])
}

export function useClaim() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (accountId: string) =>
      unwrap(
        api.POST('/api/v1/audit/accounts/{account_id}/claim', {
          params: { path: { account_id: accountId } },
        }),
      ),
    onSuccess: (_data, accountId) =>
      Promise.all([
        client.invalidateQueries({ queryKey: ['auditor', 'queue'] }),
        client.invalidateQueries({ queryKey: auditorKeys.account(accountId) }),
      ]),
  })
}

export function useRelease(accountId: string) {
  const invalidate = useInvalidateAccount(accountId)
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/v1/audit/accounts/{account_id}/release', {
          params: { path: { account_id: accountId } },
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useDecideFinding(accountId: string) {
  const invalidate = useInvalidateAccount(accountId)
  return useMutation({
    mutationFn: ({ findingId, body }: { findingId: string; body: FindingDecisionIn }) =>
      unwrap(
        api.POST('/api/v1/audit/findings/{finding_id}/decision', {
          params: { path: { finding_id: findingId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useManualGlosa(accountId: string) {
  const invalidate = useInvalidateAccount(accountId)
  return useMutation({
    mutationFn: (body: ManualGlosaIn) =>
      unwrap(
        api.POST('/api/v1/audit/accounts/{account_id}/glosas', {
          params: { path: { account_id: accountId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  })
}

/** Resposta à contestação do hospital: manter ou reverter a glosa (RF15). */
export function useReplyContestation(accountId: string) {
  const invalidate = useInvalidateAccount(accountId)
  return useMutation({
    mutationFn: ({ glosaId, body }: { glosaId: string; body: ContestationReplyIn }) =>
      unwrap(
        api.POST('/api/v1/audit/glosas/{glosa_id}/reply', {
          params: { path: { glosa_id: glosaId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useCompleteReview(accountId: string) {
  const invalidate = useInvalidateAccount(accountId)
  return useMutation({
    mutationFn: () =>
      unwrap(
        api.POST('/api/v1/audit/accounts/{account_id}/complete-review', {
          params: { path: { account_id: accountId } },
        }),
      ),
    onSuccess: invalidate,
  })
}

/**
 * Baixa um anexo com o token (o navegador não manda Bearer num link comum) e entrega como arquivo.
 * O conteúdo fica só num blob temporário, liberado logo depois do download.
 */
export async function downloadDocument(accountId: string, documentId: string, filename: string) {
  const { data, error, response } = await api.GET(
    '/api/v1/audit/accounts/{account_id}/documents/{document_id}',
    { params: { path: { account_id: accountId, document_id: documentId } }, parseAs: 'blob' },
  )
  if (error !== undefined || !response.ok || !(data instanceof Blob)) {
    throw error instanceof ApiError ? error : toApiError(response.status, error)
  }
  const url = URL.createObjectURL(data)
  try {
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.rel = 'noopener'
    link.click()
  } finally {
    URL.revokeObjectURL(url)
  }
}
