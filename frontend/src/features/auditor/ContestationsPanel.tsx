import { useState } from 'react'

import type { AccountDetail, AccountItem, ContestationDecision, Glosa } from '@/api/types'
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
import { CONTESTATION_DECISION, GLOSA_ORIGIN, GLOSA_STATUS, GLOSA_TYPE } from '@/domain/labels'
import { formatDateTime, formatMoney } from '@/lib/format'

import { ReplyDialog } from './ReplyDialog'
import { contestedGlosas } from './rules'

function glosaTarget(glosa: Glosa, item: AccountItem | undefined): string {
  if (!glosa.item_id) return 'Conta inteira'
  const code = item?.code ?? glosa.item_code ?? ''
  const description = item?.description ?? glosa.item_description ?? ''
  return [item ? `Item ${item.seq}` : 'Item', code, description].filter(Boolean).join(' · ')
}

function ContestationCard({
  glosa,
  item,
  canReply,
  onReply,
}: {
  glosa: Glosa
  item: AccountItem | undefined
  canReply: boolean
  onReply: (decision: ContestationDecision) => void
}) {
  const open = glosa.status === 'CONTESTED'
  return (
    <Card size="sm" aria-label={`Contestação da glosa de ${formatMoney(glosa.amount)}`}>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Glosa de {formatMoney(glosa.amount)}
          <Badge variant="outline">{GLOSA_TYPE[glosa.glosa_type]}</Badge>
          {glosa.rule_code && <span className="font-mono text-xs">{glosa.rule_code}</span>}
        </CardTitle>
        <CardDescription>
          {glosaTarget(glosa, item)} · {GLOSA_ORIGIN[glosa.origin]}
        </CardDescription>
        <CardAction>
          <Badge variant={open ? 'default' : 'secondary'}>{GLOSA_STATUS[glosa.status]}</Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <div>
          <p className="text-muted-foreground">Motivo da glosa</p>
          <p>{glosa.reason}</p>
        </div>
        {glosa.contestations.map((c) => (
          <div key={c.id} className="flex flex-col gap-2 rounded-md border p-3">
            <div>
              <p className="text-muted-foreground">
                Contestação de {c.created_by} em {formatDateTime(c.created_at)}
              </p>
              <p className="whitespace-pre-line">{c.argument}</p>
            </div>
            {c.reply && (
              <div className="border-l-2 pl-3">
                <p className="text-muted-foreground">
                  {c.decision ? CONTESTATION_DECISION[c.decision] : 'Resposta'} por {c.replied_by}
                  {c.replied_at ? ` em ${formatDateTime(c.replied_at)}` : ''}
                </p>
                <p className="whitespace-pre-line">{c.reply}</p>
              </div>
            )}
          </div>
        ))}
      </CardContent>
      {open && canReply && (
        <CardFooter className="gap-2">
          <Button
            size="sm"
            onClick={() => {
              onReply('MAINTAIN')
            }}
          >
            Manter glosa
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              onReply('REVERSE')
            }}
          >
            Reverter glosa
          </Button>
        </CardFooter>
      )}
    </Card>
  )
}

/** Contestações do hospital e a resposta do auditor (RF15). Os anexos ficam na aba Documentos. */
export function ContestationsPanel({
  account,
  canReply,
}: {
  account: AccountDetail
  canReply: boolean
}) {
  const [replying, setReplying] = useState<{
    glosa: Glosa
    decision: ContestationDecision
  } | null>(null)
  const items = new Map(account.items.map((i) => [i.id, i]))
  const glosas = contestedGlosas(account)

  if (glosas.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>Nenhuma contestação</EmptyTitle>
          <EmptyDescription>O hospital não contestou glosas desta conta.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      {glosas.map((glosa) => (
        <ContestationCard
          key={glosa.id}
          glosa={glosa}
          item={glosa.item_id ? items.get(glosa.item_id) : undefined}
          canReply={canReply}
          onReply={(decision) => {
            setReplying({ glosa, decision })
          }}
        />
      ))}
      {replying && (
        <ReplyDialog
          accountId={account.id}
          glosa={replying.glosa}
          decision={replying.decision}
          onClose={() => {
            setReplying(null)
          }}
        />
      )}
    </div>
  )
}
