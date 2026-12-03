import type { AccountDetail, DocumentInfo, Finding, Glosa } from '@/api/types'

/** Mesmas regras da API (audit/service.py), só para habilitar botões e explicar o porquê. */
export const MIN_NOTE_LENGTH = 10
export const MAX_NOTE_LENGTH = 4000

export function canDecide(account: AccountDetail, me: string): boolean {
  return account.status === 'PENDING_REVIEW' && account.assigned_auditor === me
}

/** Responder contestação: conta contestada e atribuída a quem responde (audit/service.py). */
export function canReply(account: AccountDetail, me: string): boolean {
  return account.status === 'CONTESTED' && account.assigned_auditor === me
}

/** Glosas com contestação (aberta ou já respondida), as abertas primeiro. */
export function contestedGlosas(account: AccountDetail): Glosa[] {
  return account.glosas
    .filter((g) => g.contestations.length > 0)
    .sort((a, b) => Number(b.status === 'CONTESTED') - Number(a.status === 'CONTESTED'))
}

export function openFindings(account: AccountDetail): Finding[] {
  return account.findings.filter((f) => f.status === 'OPEN')
}

/** Motivo para não concluir a revisão, ou null quando pode concluir. */
export function completeReviewBlocker(account: AccountDetail, me: string): string | null {
  if (account.assigned_auditor !== me) return 'A conta precisa estar com você.'
  if (account.status !== 'PENDING_REVIEW') return 'A conta não está em revisão.'
  const open = openFindings(account).length
  if (open > 0) return `Falta decidir ${open} ${open === 1 ? 'ocorrência' : 'ocorrências'}.`
  return null
}

export type FindingGroup = 'FATAL' | 'NON_FATAL' | 'AI'

export function findingGroup(finding: Finding): FindingGroup {
  if (finding.source === 'AI') return 'AI'
  return finding.severity === 'FATAL' ? 'FATAL' : 'NON_FATAL'
}

export const FINDING_GROUPS: { key: FindingGroup; title: string; description: string }[] = [
  {
    key: 'AI',
    title: 'Sugestões da IA',
    description: 'Nunca viram glosa sem a sua decisão. Confira a evidência antes de confirmar.',
  },
  {
    key: 'NON_FATAL',
    title: 'Regras não fatais',
    description: 'Ocorrências das regras que dependem da sua análise.',
  },
  {
    key: 'FATAL',
    title: 'Regras fatais',
    description: 'Glosadas automaticamente na pré-auditoria (regras administrativas objetivas).',
  },
]

/** Abertas primeiro; depois na ordem em que vieram. */
export function sortFindings(findings: Finding[]): Finding[] {
  return [...findings].sort((a, b) => Number(b.status === 'OPEN') - Number(a.status === 'OPEN'))
}

/** Endereço da mesa da conta. */
export function accountPath(accountId: string): string {
  return `/auditoria/contas/${accountId}`
}

/** A API descreve os anexos como objetos livres; só os bem formados são listados. */
export function asDocuments(raw: AccountDetail['documents']): DocumentInfo[] {
  return raw.flatMap((d) => {
    const { id, filename, content_type, size_bytes, sha256, created_at } = d
    return typeof id === 'string' && typeof filename === 'string'
      ? [
          {
            id,
            filename,
            content_type: typeof content_type === 'string' ? content_type : '',
            size_bytes: typeof size_bytes === 'number' ? size_bytes : 0,
            sha256: typeof sha256 === 'string' ? sha256 : '',
            created_at: typeof created_at === 'string' ? created_at : '',
          },
        ]
      : []
  })
}
