import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api, unwrap } from '@/api/client'

import type {
  AuditLogEntry,
  BaselineIn,
  ChainVerification,
  ComparisonRow,
  DeadJob,
  HospitalIn,
  HospitalPatch,
  HospitalSecret,
  RuleBody,
  RuleCreate,
  RuleKindInfo,
  Summary,
} from './types'

export const gestorKeys = {
  rules: (activeOnly: boolean) => ['gestor', 'rules', { activeOnly }] as const,
  kinds: ['gestor', 'rule-kinds'] as const,
  contracts: ['gestor', 'contracts'] as const,
  hospitals: ['gestor', 'hospitals'] as const,
  summary: (start: string, end: string) => ['gestor', 'summary', { start, end }] as const,
  comparison: (start: string, end: string) => ['gestor', 'comparison', { start, end }] as const,
  auditLog: (entityId: string, limit: number) =>
    ['gestor', 'audit-log', { entityId, limit }] as const,
  verify: ['gestor', 'audit-log', 'verify'] as const,
  deadJobs: ['gestor', 'dead-jobs'] as const,
}

// ------------------------------------------------------------------------------------- regras
export function useRules(activeOnly: boolean) {
  return useQuery({
    queryKey: gestorKeys.rules(activeOnly),
    queryFn: () =>
      unwrap(api.GET('/api/v1/rules', { params: { query: { active_only: activeOnly } } })),
  })
}

export function useRuleKinds() {
  return useQuery({
    queryKey: gestorKeys.kinds,
    queryFn: async () =>
      (await unwrap(api.GET('/api/v1/rules/kinds'))) as unknown as RuleKindInfo[],
    staleTime: Infinity,
  })
}

export function useContracts(enabled = true) {
  return useQuery({
    queryKey: gestorKeys.contracts,
    queryFn: () => unwrap(api.GET('/api/v1/admin/contracts')),
    enabled,
  })
}

function useInvalidateRules() {
  const client = useQueryClient()
  return () => client.invalidateQueries({ queryKey: ['gestor', 'rules'] })
}

export function useCreateRule() {
  const invalidate = useInvalidateRules()
  return useMutation({
    mutationFn: (body: RuleCreate) => unwrap(api.POST('/api/v1/rules', { body })),
    onSuccess: invalidate,
  })
}

export function useNewRuleVersion() {
  const invalidate = useInvalidateRules()
  return useMutation({
    mutationFn: ({ ruleId, body }: { ruleId: string; body: RuleBody }) =>
      unwrap(
        api.POST('/api/v1/rules/{rule_id}/versions', {
          params: { path: { rule_id: ruleId } },
          body,
        }),
      ),
    onSuccess: invalidate,
  })
}

export function useDeactivateRule() {
  const invalidate = useInvalidateRules()
  return useMutation({
    mutationFn: (ruleId: string) =>
      unwrap(
        api.POST('/api/v1/rules/{rule_id}/deactivate', { params: { path: { rule_id: ruleId } } }),
      ),
    onSuccess: invalidate,
  })
}

// --------------------------------------------------------------------------------- indicadores
export function useSummary(start: string, end: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: gestorKeys.summary(start, end),
    queryFn: async () =>
      (await unwrap(
        api.GET('/api/v1/analytics/summary', { params: { query: { start, end } } }),
      )) as unknown as Summary,
  })
}

export function useComparison(start: string, end: string, enabled = true) {
  return useQuery({
    enabled,
    queryKey: gestorKeys.comparison(start, end),
    queryFn: async () =>
      (await unwrap(
        api.GET('/api/v1/analytics/comparison', { params: { query: { start, end } } }),
      )) as unknown as ComparisonRow[],
  })
}

export function useSetBaseline() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ metric, body }: { metric: string; body: BaselineIn }) =>
      unwrap(
        api.PUT('/api/v1/analytics/baselines/{metric}', { params: { path: { metric } }, body }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: ['gestor', 'comparison'] }),
  })
}

// --------------------------------------------------------------------------------- prestadores
export function useHospitals() {
  return useQuery({
    queryKey: gestorKeys.hospitals,
    queryFn: () => unwrap(api.GET('/api/v1/admin/hospitals')),
  })
}

/**
 * O segredo do webhook só existe na resposta destas mutações. Ele não entra no cache do React
 * Query: quem chama mostra uma vez e descarta (mutation.reset()).
 */
export function useCreateHospital() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async (body: HospitalIn) =>
      (await unwrap(api.POST('/api/v1/admin/hospitals', { body }))) as unknown as HospitalSecret,
    onSuccess: () => client.invalidateQueries({ queryKey: gestorKeys.hospitals }),
  })
}

export function usePatchHospital() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: async ({ code, body }: { code: string; body: HospitalPatch }) =>
      (await unwrap(
        api.PATCH('/api/v1/admin/hospitals/{code}', { params: { path: { code } }, body }),
      )) as unknown as HospitalSecret,
    onSuccess: () => client.invalidateQueries({ queryKey: gestorKeys.hospitals }),
  })
}

// ------------------------------------------------------------------------------ trilha e jobs
export function useAuditLog(entityId: string, limit: number) {
  return useQuery({
    queryKey: gestorKeys.auditLog(entityId, limit),
    queryFn: async () =>
      (await unwrap(
        api.GET('/api/v1/admin/audit-log', {
          params: { query: { entity_id: entityId || undefined, limit } },
        }),
      )) as unknown as AuditLogEntry[],
  })
}

export function useVerifyChain() {
  return useQuery({
    queryKey: gestorKeys.verify,
    queryFn: async () =>
      (await unwrap(api.GET('/api/v1/admin/audit-log/verify'))) as unknown as ChainVerification,
  })
}

export function useDeadJobs() {
  return useQuery({
    queryKey: gestorKeys.deadJobs,
    queryFn: async () => (await unwrap(api.GET('/api/v1/admin/jobs/dead'))) as unknown as DeadJob[],
  })
}

export function useRetryJob() {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (jobId: number) =>
      unwrap(
        api.POST('/api/v1/admin/jobs/{job_id}/retry', { params: { path: { job_id: jobId } } }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: gestorKeys.deadJobs }),
  })
}
