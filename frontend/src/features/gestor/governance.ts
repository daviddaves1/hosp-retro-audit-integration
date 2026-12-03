import type { GlosaType, Severity } from '@/api/types'

/**
 * Trava de governança (S1-BE-04, ADR-003): regra ASSISTENCIAL nunca é FATAL, porque glosa
 * assistencial depende de julgamento clínico e sempre passa pelo auditor. A API recusa a
 * combinação; a tela nem deixa escolher.
 */
export function isBlockedCombination(severity: Severity, glosaType: GlosaType): boolean {
  return glosaType === 'ASSISTENCIAL' && severity === 'FATAL'
}

export const ASSISTENCIAL_FATAL_MESSAGE =
  'Regra assistencial nunca é fatal: a glosa assistencial sempre passa pela análise do auditor.'

export const RULE_CODE_PATTERN = /^[A-Z][A-Z0-9_]{2,63}$/

/** Data de hoje (AAAA-MM-DD) no fuso de Brasília, para o início da vigência. */
export function todayIso(now: Date = new Date()): string {
  return new Intl.DateTimeFormat('sv-SE', { timeZone: 'America/Sao_Paulo' }).format(now)
}
