import { ArrowLeftIcon, CheckIcon, MessageSquareWarningIcon } from 'lucide-react'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
import type { Glosa, ProviderAccount } from '@/api/types'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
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
import { Skeleton } from '@/components/ui/skeleton'
import { ACCOUNT_STATUS, CONTESTATION_DECISION, GLOSA_STATUS, GLOSA_TYPE } from '@/domain/labels'
import { DeadlineBadge } from '@/features/auditor/DeadlineBadge'
import { formatDate, formatDateTime, formatMoney } from '@/lib/format'

import { useAcceptGlosa, useProviderAccount } from './api'
import { ContestDialog } from './ContestDialog'
import { ResultCard } from './ResultCard'
import { canRespond, glosaTotal, hasResult, pendingGlosas } from './rules'

const LIST_PATH = '/prestador/contas'

function glosaTarget(glosa: Glosa): string {
  if (!glosa.item_id) return 'Conta inteira'
  return ['Item', glosa.item_code, glosa.item_description].filter(Boolean).join(' · ')
}

function AcceptButton({ glosa }: { glosa: Glosa }) {
  const accept = useAcceptGlosa()
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button
          variant="outline"
          disabled={accept.isPending}
          aria-label={`Aceitar a glosa de ${formatMoney(glosa.amount)}`}
        >
          <CheckIcon data-icon="inline-start" />
          Aceitar
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Aceitar a glosa de {formatMoney(glosa.amount)}?</AlertDialogTitle>
          <AlertDialogDescription>
            O valor sai do pagamento da conta. Depois de aceita, a glosa não pode ser contestada.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              accept.mutate(glosa.id, {
                onSuccess: () => toast.success(`Glosa de ${formatMoney(glosa.amount)} aceita.`),
                onError: (error) => toast.error(errorMessage(error)),
              })
            }}
          >
            Aceitar glosa
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function GlosaCard({
  account,
  glosa,
  onContest,
}: {
  account: ProviderAccount
  glosa: Glosa
  onContest: () => void
}) {
  const respond = canRespond(account, glosa)
  return (
    <Card size="sm" aria-label={`Glosa de ${formatMoney(glosa.amount)}`}>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Glosa de {formatMoney(glosa.amount)}
          <Badge variant="outline">{GLOSA_TYPE[glosa.glosa_type]}</Badge>
          {glosa.rule_code && <span className="font-mono text-xs">{glosa.rule_code}</span>}
        </CardTitle>
        <CardDescription>{glosaTarget(glosa)}</CardDescription>
        <CardAction>
          <Badge variant={respond ? 'default' : 'secondary'}>
            {respond ? 'A responder' : GLOSA_STATUS[glosa.status]}
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <div>
          <p className="text-muted-foreground">Motivo</p>
          <p className="whitespace-pre-line">{glosa.reason}</p>
        </div>
        {glosa.contestations.map((c) => (
          <div key={c.id} className="flex flex-col gap-2 rounded-md border p-3">
            <div>
              <p className="text-muted-foreground">
                Contestação de {c.created_by} em {formatDateTime(c.created_at)}
              </p>
              <p className="whitespace-pre-line">{c.argument}</p>
            </div>
            {c.reply ? (
              <div className="border-l-2 pl-3">
                <p className="text-muted-foreground">
                  {c.decision ? CONTESTATION_DECISION[c.decision] : 'Resposta'} pela auditoria
                  {c.replied_at ? ` em ${formatDateTime(c.replied_at)}` : ''}
                </p>
                <p className="whitespace-pre-line">{c.reply}</p>
              </div>
            ) : (
              <p className="text-muted-foreground">Aguardando a resposta da auditoria.</p>
            )}
          </div>
        ))}
      </CardContent>
      {respond && (
        <CardFooter className="flex flex-wrap gap-2">
          <AcceptButton glosa={glosa} />
          <Button
            onClick={onContest}
            aria-label={`Contestar a glosa de ${formatMoney(glosa.amount)}`}
          >
            <MessageSquareWarningIcon data-icon="inline-start" />
            Contestar
          </Button>
        </CardFooter>
      )}
    </Card>
  )
}

function Summary({ account }: { account: ProviderAccount }) {
  const rows: [string, React.ReactNode][] = [
    ['Guia', account.guide_number],
    ['Valor cobrado', formatMoney(account.total_billed)],
    // Soma de todas as glosas, inclusive de honorários fora do total cobrado (ver o resultado)
    ['Total das glosas', account.glosas.length > 0 ? formatMoney(glosaTotal(account)) : '—'],
    [
      'Prazo de pagamento',
      account.status === 'PAID' ? (
        formatDate(account.payment_deadline)
      ) : (
        <DeadlineBadge key="prazo" deadline={account.payment_deadline} />
      ),
    ],
  ]
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-4">
      {rows.map(([label, value]) => (
        <div key={label} className="flex flex-col">
          <dt className="text-muted-foreground">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

export function ProviderAccountPage() {
  const { accountId = '' } = useParams()
  const query = useProviderAccount(accountId)
  const [contesting, setContesting] = useState<Glosa | null>(null)

  const back = (
    <Button variant="ghost" size="sm" asChild className="self-start">
      <Link to={LIST_PATH}>
        <ArrowLeftIcon data-icon="inline-start" />
        Contas
      </Link>
    </Button>
  )

  if (query.isError) {
    return (
      <div className="flex flex-col gap-4">
        {back}
        <ErrorAlert error={query.error} title="Não foi possível abrir a conta" />
      </div>
    )
  }
  const account = query.data
  if (!account) {
    return (
      <div className="flex flex-col gap-4" aria-label="Carregando a conta">
        {back}
        <Skeleton className="h-32 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  const pending = pendingGlosas(account).length

  return (
    <div className="flex flex-col gap-4">
      {back}
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            Conta {account.external_id}
            <Badge variant="outline">{ACCOUNT_STATUS[account.status]}</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Summary account={account} />
          {pending > 0 && (
            <Alert>
              <MessageSquareWarningIcon aria-hidden />
              <AlertTitle>
                {pending === 1
                  ? '1 glosa espera a sua resposta'
                  : `${pending} glosas esperam a sua resposta`}
              </AlertTitle>
              <AlertDescription>
                Aceite ou conteste cada uma. A conta é finalizada quando todas estiverem resolvidas.
              </AlertDescription>
            </Alert>
          )}
          {account.rejection_reasons.length > 0 && (
            <Alert variant="destructive">
              <AlertTitle>Conta rejeitada na entrada</AlertTitle>
              <AlertDescription>
                <ul className="list-disc pl-4">
                  {account.rejection_reasons.map((reason) => (
                    <li key={reason}>{reason}</li>
                  ))}
                </ul>
                <p>Corrija no sistema do hospital e envie a conta de novo.</p>
              </AlertDescription>
            </Alert>
          )}
        </CardContent>
      </Card>

      {hasResult(account) && <ResultCard accountId={account.id} />}

      <section className="flex flex-col gap-3" aria-label="Glosas">
        <h2 className="text-base font-semibold">Glosas ({account.glosas.length})</h2>
        {account.glosas.length === 0 ? (
          <Empty>
            <EmptyHeader>
              <EmptyTitle>Nenhuma glosa</EmptyTitle>
              <EmptyDescription>
                {account.status === 'RECEIVED' || account.status === 'PENDING_REVIEW'
                  ? 'A conta ainda está em auditoria.'
                  : 'A auditoria não glosou nada nesta conta.'}
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        ) : (
          account.glosas.map((glosa) => (
            <GlosaCard
              key={glosa.id}
              account={account}
              glosa={glosa}
              onContest={() => {
                setContesting(glosa)
              }}
            />
          ))
        )}
      </section>

      {contesting && (
        <ContestDialog
          glosa={contesting}
          onClose={() => {
            setContesting(null)
          }}
        />
      )}
    </div>
  )
}
