/**
 * Rótulos em português dos enums da API (domain/enums.py). `Record<Enum, string>` obriga a cobrir
 * todos os valores: um estado novo no backend quebra o typecheck depois do `npm run gen:api`.
 */
import type {
  AccountStatus,
  ClinicalPhase,
  ContestationDecision,
  FindingSource,
  FindingStatus,
  GlosaOrigin,
  GlosaStatus,
  GlosaType,
  ItemCategory,
  RuleScope,
  Severity,
} from '@/api/types'

export const ACCOUNT_STATUS: Record<AccountStatus, string> = {
  RECEIVED: 'Recebida',
  REJECTED: 'Rejeitada',
  PENDING_REVIEW: 'Em revisão',
  AWAITING_PROVIDER: 'Aguardando hospital',
  CONTESTED: 'Contestada',
  FINALIZED: 'Finalizada',
  XML_CONFERRED: 'XML conferido',
  XML_DIVERGENT: 'XML divergente',
  PAID: 'Paga',
}

export const FINDING_STATUS: Record<FindingStatus, string> = {
  OPEN: 'Aberta',
  AUTO_APPLIED: 'Glosa automática',
  CONFIRMED: 'Confirmada',
  DISMISSED: 'Descartada',
}

export const FINDING_SOURCE: Record<FindingSource, string> = {
  RULE: 'Regra',
  AI: 'IA',
}

export const SEVERITY: Record<Severity, string> = {
  FATAL: 'Fatal',
  NON_FATAL: 'Não fatal',
}

export const GLOSA_TYPE: Record<GlosaType, string> = {
  ADMINISTRATIVA: 'Administrativa',
  ASSISTENCIAL: 'Assistencial',
}

export const GLOSA_STATUS: Record<GlosaStatus, string> = {
  NOTIFIED: 'Notificada',
  ACCEPTED: 'Aceita',
  CONTESTED: 'Contestada',
  MAINTAINED: 'Mantida',
  REVERSED: 'Revertida',
}

export const GLOSA_ORIGIN: Record<GlosaOrigin, string> = {
  AUTO_FATAL: 'Regra fatal',
  AUDITOR_CONFIRMED: 'Ocorrência confirmada',
  AUDITOR_MANUAL: 'Manual',
}

export const ITEM_CATEGORY: Record<ItemCategory, string> = {
  HONORARIO: 'Honorário',
  OPME: 'OPME',
  TAXA: 'Taxa',
  DIARIA: 'Diária',
  MATERIAL: 'Material',
  MEDICAMENTO: 'Medicamento',
  PROCEDIMENTO: 'Procedimento',
}

/** Fase da cirurgia do item (informada pelo hospital ou inferida pelo setor e pela data). */
export const CLINICAL_PHASE: Record<ClinicalPhase, string> = {
  PRE_OP: 'Pré-operatória',
  INTRA_OP: 'Intraoperatória',
  POST_OP: 'Pós-operatória',
}

/** Tipo de atendimento. Na conta vem como texto livre: valor desconhecido aparece como veio. */
export const CARE_TYPE: Record<string, string> = {
  INTERNACAO: 'Internação',
  AMBULATORIAL: 'Ambulatorial',
  URGENCIA: 'Urgência',
}

export const CONTESTATION_DECISION: Record<ContestationDecision, string> = {
  MAINTAIN: 'Glosa mantida',
  REVERSE: 'Glosa revertida',
}

/** Abrangência da regra (RN04: a precedência entre local e nacional vem do contrato). */
export const RULE_SCOPE: Record<RuleScope, string> = {
  NATIONAL: 'Nacional',
  OPERATOR: 'Operadora',
  CONTRACT: 'Contrato',
}
