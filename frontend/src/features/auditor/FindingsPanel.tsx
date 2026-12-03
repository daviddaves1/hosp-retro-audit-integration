import { BotIcon } from 'lucide-react'
import { useState } from 'react'

import type { AccountDetail, AccountItem, Finding } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { CLINICAL_PHASE, FINDING_STATUS, GLOSA_TYPE, ITEM_CATEGORY } from '@/domain/labels'
import { formatDateTime, formatMoney } from '@/lib/format'

import { DecisionDialog, type Decision } from './DecisionDialog'
import { EvidenceView } from './EvidenceView'
import { FINDING_GROUPS, findingGroup, sortFindings } from './rules'

function statusVariant(finding: Finding) {
  if (finding.status === 'OPEN') return 'default' as const
  if (finding.status === 'DISMISSED') return 'outline' as const
  return 'secondary' as const
}

function itemLine(item: AccountItem): string {
  const parts = [`Item ${item.seq}`, ITEM_CATEGORY[item.category], item.code, item.description]
  if (item.sector) parts.push(item.sector)
  if (item.clinical_phase) parts.push(`fase ${CLINICAL_PHASE[item.clinical_phase].toLowerCase()}`)
  return parts.join(' · ')
}

function FindingCard({
  finding,
  item,
  decidable,
  onDecide,
}: {
  finding: Finding
  item: AccountItem | undefined
  decidable: boolean
  onDecide: (decision: Decision) => void
}) {
  return (
    <Card size="sm" aria-label={`Ocorrência ${finding.rule_code}`}>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {finding.source === 'AI' && <BotIcon aria-label="Sugestão da IA" />}
          <span className="font-mono text-sm">{finding.rule_code}</span>
          {finding.rule_version !== null && (
            <span className="text-xs text-muted-foreground">v{finding.rule_version}</span>
          )}
          <Badge variant="outline">{GLOSA_TYPE[finding.glosa_type]}</Badge>
        </CardTitle>
        <CardDescription>{item ? itemLine(item) : 'Conta inteira'}</CardDescription>
        <CardAction>
          <Badge variant={statusVariant(finding)}>{FINDING_STATUS[finding.status]}</Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p className="text-sm">{finding.message}</p>
        <p className="text-sm">
          Valor sugerido: <strong>{formatMoney(finding.suggested_amount)}</strong>
        </p>
        <details className="rounded-md border p-3">
          <summary className="cursor-pointer text-sm font-medium">Evidência</summary>
          <div className="pt-3">
            <EvidenceView evidence={finding.evidence} />
          </div>
        </details>
        {finding.decided_by && (
          <p className="text-xs text-muted-foreground">
            Decidida por {finding.decided_by}
            {finding.decided_at ? ` em ${formatDateTime(finding.decided_at)}` : ''}
            {finding.decision_note ? `: ${finding.decision_note}` : ''}
          </p>
        )}
      </CardContent>
      {decidable && finding.status === 'OPEN' && (
        <CardFooter className="gap-2">
          <Button
            size="sm"
            onClick={() => {
              onDecide('CONFIRM')
            }}
          >
            Confirmar
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              onDecide('DISMISS')
            }}
          >
            Descartar
          </Button>
        </CardFooter>
      )}
    </Card>
  )
}

export function FindingsPanel({
  account,
  decidable,
}: {
  account: AccountDetail
  decidable: boolean
}) {
  const [deciding, setDeciding] = useState<{ finding: Finding; decision: Decision } | null>(null)
  const items = new Map(account.items.map((i) => [i.id, i]))

  if (account.findings.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>Nenhuma ocorrência</EmptyTitle>
          <EmptyDescription>A pré-auditoria não apontou nada nesta conta.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return (
    <div className="flex flex-col gap-6">
      {FINDING_GROUPS.map((group) => {
        const findings = sortFindings(account.findings.filter((f) => findingGroup(f) === group.key))
        if (findings.length === 0) return null
        return (
          <section key={group.key} className="flex flex-col gap-3" aria-label={group.title}>
            <div>
              <h2 className="font-medium">
                {group.title} <span className="text-muted-foreground">({findings.length})</span>
              </h2>
              <p className="text-sm text-muted-foreground">{group.description}</p>
            </div>
            {findings.map((finding) => (
              <FindingCard
                key={finding.id}
                finding={finding}
                item={finding.item_id ? items.get(finding.item_id) : undefined}
                decidable={decidable}
                onDecide={(decision) => {
                  setDeciding({ finding, decision })
                }}
              />
            ))}
          </section>
        )
      })}
      {deciding && (
        <DecisionDialog
          accountId={account.id}
          finding={deciding.finding}
          decision={deciding.decision}
          onClose={() => {
            setDeciding(null)
          }}
        />
      )}
    </div>
  )
}
