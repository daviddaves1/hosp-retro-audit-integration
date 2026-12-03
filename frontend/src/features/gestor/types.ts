/**
 * Formato das respostas que a OpenAPI descreve só como objeto livre. Espelham o backend:
 * analytics/service.py (summary, comparison) e admin/api.py (criação de prestador, trilha,
 * verificação da cadeia e trabalhos mortos). Mudou lá? Mude aqui.
 */
import type { components } from '@/api/schema'

type Schemas = components['schemas']

export type Rule = Schemas['RuleOut']
export type RuleCreate = Schemas['RuleCreate']
export type RuleBody = Schemas['RuleBody']
export type RuleScope = Schemas['RuleScope']
export type Hospital = Schemas['HospitalOut']
export type HospitalIn = Schemas['HospitalIn']
export type HospitalPatch = Schemas['HospitalPatch']
export type Contract = Schemas['ContractOut']
export type BaselineIn = Schemas['BaselineIn']

/** Item de GET /rules/kinds (rules_engine/kinds.py::kinds_catalog). */
export interface RuleKindInfo {
  kind: string
  title: string
  description: string
  params_schema: JsonSchema
}

/** Subconjunto do JSON Schema que o Pydantic gera para os parâmetros das regras. */
export interface JsonSchema {
  type?: string
  title?: string
  description?: string
  default?: unknown
  enum?: string[]
  items?: JsonSchema
  anyOf?: JsonSchema[]
  $ref?: string
  $defs?: Record<string, JsonSchema>
  properties?: Record<string, JsonSchema>
  required?: string[]
  minimum?: number
  maximum?: number
  exclusiveMinimum?: number
  minItems?: number
}

export interface Summary {
  period: { from: string; to: string }
  accounts: { received: number; rejected_on_ingestion: number; by_status: Record<string, number> }
  billing: {
    total_billed: string
    total_glosa_effective: string
    glosa_rate_pct: number | null
    glosa_reversed_after_contestation: string
    by_type: Record<string, { count: number; amount: string }>
  }
  times_days: {
    closing_to_finalized: number | null
    closing_to_payment: number | null
    received_to_pre_audit: number | null
    review_duration: number | null
  }
  top_glosa_rules: { rule_code: string; count: number; amount: string }[]
  decisions_per_auditor: { auditor: string; decisions: number }[]
  ai_suggestions: Record<string, number>
}

export interface ComparisonRow {
  metric: string
  label: string
  baseline: number | null
  baseline_source: string | null
  current: number | null
  delta: number | null
}

/** POST /admin/hospitals e PATCH com rotação: o segredo vem só nesta resposta. */
export interface HospitalSecret {
  code: string
  webhook_secret?: string
}

export interface AuditLogEntry {
  id: number
  at: string
  actor: string
  roles: string[] | null
  action: string
  entity_type: string
  entity_id: string
  details: Record<string, unknown> | null
  hash: string
}

export interface ChainVerification {
  valid: boolean
  entries_checked: number
  first_invalid_id: number | null
}

export interface DeadJob {
  id: number
  kind: string
  attempts: number
  last_error: string | null
  updated_at: string
}
