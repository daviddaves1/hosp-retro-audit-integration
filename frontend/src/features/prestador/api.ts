import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/api/client'
import type { AccountStatus } from '@/api/types'

import type { ProviderNotification } from './rules'

/** Portal do hospital (RF15–RF17): a API só devolve as contas do hospital_code do token. */
export const prestadorKeys = {
  all: ['prestador'] as const,
  accounts: (status: AccountStatus | null, page: number) =>
    ['prestador', 'accounts', { status, page }] as const,
  account: (id: string) => ['prestador', 'account', id] as const,
  result: (id: string) => ['prestador', 'result', id] as const,
  notifications: (pendingOnly: boolean) => ['prestador', 'notifications', { pendingOnly }] as const,
}

export const ACCOUNTS_PAGE_SIZE = 50

export function useProviderAccounts(status: AccountStatus | null, page: number) {
  return useQuery({
    queryKey: prestadorKeys.accounts(status, page),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/provider/accounts', {
          params: {
            query: {
              status,
              limit: ACCOUNTS_PAGE_SIZE,
              offset: page * ACCOUNTS_PAGE_SIZE,
            },
          },
        }),
      ),
    placeholderData: (previous) => previous,
  })
}

export function useProviderAccount(accountId: string) {
  return useQuery({
    queryKey: prestadorKeys.account(accountId),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/provider/accounts/{account_id}', {
          params: { path: { account_id: accountId } },
        }),
      ),
  })
}

export function useResult(accountId: string, enabled: boolean) {
  return useQuery({
    queryKey: prestadorKeys.result(accountId),
    queryFn: () =>
      unwrap(
        api.GET('/api/v1/provider/accounts/{account_id}/result', {
          params: { path: { account_id: accountId } },
        }),
      ),
    enabled,
  })
}

export function useNotifications(pendingOnly: boolean) {
  return useQuery({
    queryKey: prestadorKeys.notifications(pendingOnly),
    queryFn: async () =>
      (await unwrap(
        api.GET('/api/v1/provider/notifications', {
          params: { query: { pending_only: pendingOnly, limit: 200 } },
        }),
      )) as unknown as ProviderNotification[],
  })
}

/** Qualquer resposta muda a conta, a lista e, se a conta for finalizada, o resultado. */
function useInvalidateAll() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: prestadorKeys.all })
}

export function useAcceptGlosa() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: (glosaId: string) =>
      unwrap(
        api.POST('/api/v1/provider/glosas/{glosa_id}/accept', {
          params: { path: { glosa_id: glosaId } },
        }),
      ),
    onSuccess: invalidate,
  })
}

/** Contestação em multipart/form-data: o argumento e até 5 anexos (PDF, PNG ou JPEG). */
export function useContestGlosa() {
  const invalidate = useInvalidateAll()
  return useMutation({
    mutationFn: ({
      glosaId,
      argument,
      files,
    }: {
      glosaId: string
      argument: string
      files: File[]
    }) =>
      unwrap(
        api.POST('/api/v1/provider/glosas/{glosa_id}/contest', {
          params: { path: { glosa_id: glosaId } },
          body: { argument },
          bodySerializer: (body) => {
            const form = new FormData()
            form.append('argument', body.argument)
            for (const file of files) form.append('files', file, file.name)
            return form
          },
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useAckNotification() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (ids: string[]) =>
      Promise.all(
        ids.map((id) =>
          unwrap(
            api.POST('/api/v1/provider/notifications/{notification_id}/ack', {
              params: { path: { notification_id: id } },
            }),
          ),
        ),
      ),
    onSettled: () => client.invalidateQueries({ queryKey: ['prestador', 'notifications'] }),
  })
}
