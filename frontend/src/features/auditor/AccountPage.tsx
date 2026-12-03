import { ArrowLeftIcon, BotIcon, CheckCheckIcon, UndoIcon, UserRoundCheckIcon } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router'
import { toast } from 'sonner'

import { ApiError } from '@/api/errors'
import type { AccountDetail } from '@/api/types'
import { usePrincipal } from '@/auth/context'
import { errorMessage } from '@/api/errors'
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
import { Card, CardContent, CardHeader, CardTitle, CardAction } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { ACCOUNT_STATUS, CARE_TYPE } from '@/domain/labels'
import { formatDateTime, formatMoney } from '@/lib/format'

import { useAccount, useClaim, useCompleteReview, useRelease } from './api'
import { DeadlineBadge } from './DeadlineBadge'
import { ContestationsPanel } from './ContestationsPanel'
import { DocumentsPanel } from './DocumentsPanel'
import { FindingsPanel } from './FindingsPanel'
import { GlosasPanel } from './GlosasPanel'
import { ItemsTable } from './ItemsTable'
import {
  asDocuments,
  canDecide,
  canReply,
  completeReviewBlocker,
  contestedGlosas,
  openFindings,
} from './rules'

const QUEUE_PATH = '/auditoria/fila'

function openLabel(n: number): string {
  return n === 1 ? '1 aberta' : `${n} abertas`
}

function Summary({ account }: { account: AccountDetail }) {
  const rows: [string, React.ReactNode][] = [
    ['Hospital', account.hospital_code],
    ['Conta', account.external_id],
    ['Guia', `${account.guide_number}${account.authorization_linked ? '' : ' (não vinculada)'}`],
    ['Carteirinha', `final ${account.beneficiary_card_last4}`],
    ['Contrato', account.contract_code ?? '—'],
    ['Procedimento principal', account.main_procedure_code],
    ['CID', account.cid_code],
    [
      'Atendimento',
      `${CARE_TYPE[account.care_type] ?? account.care_type}${account.accommodation ? ` · ${account.accommodation}` : ''}`,
    ],
    [
      'Internação',
      `${formatDateTime(account.admission_at)} a ${formatDateTime(account.discharge_at)}`,
    ],
    ['Fechamento', formatDateTime(account.closed_at)],
    ['Total da conta', formatMoney(account.total_billed)],
    ['Honorários fora do total', formatMoney(account.fees_outside_total)],
    ['Prazo de pagamento', <DeadlineBadge key="prazo" deadline={account.payment_deadline} />],
  ]
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
      {rows.map(([label, value]) => (
        <div key={label} className="flex flex-col">
          <dt className="text-muted-foreground">{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function ReleaseButton({ accountId }: { accountId: string }) {
  const navigate = useNavigate()
  const release = useRelease(accountId)
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button variant="outline" disabled={release.isPending}>
          <UndoIcon data-icon="inline-start" />
          Devolver à fila
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Devolver a conta à fila?</AlertDialogTitle>
          <AlertDialogDescription>
            Outro auditor poderá assumi-la. As decisões já registradas continuam valendo.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              release.mutate(undefined, {
                onSuccess: () => {
                  toast.success('Conta devolvida à fila.')
                  void navigate(QUEUE_PATH)
                },
                onError: (error) => toast.error(errorMessage(error)),
              })
            }}
          >
            Devolver
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

function CompleteReviewButton({
  account,
  blocker,
}: {
  account: AccountDetail
  blocker: string | null
}) {
  const complete = useCompleteReview(account.id)
  const hasGlosas = account.glosas.some((g) => g.status !== 'REVERSED')
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button disabled={blocker !== null || complete.isPending}>
          {complete.isPending ? (
            <Spinner data-icon="inline-start" />
          ) : (
            <CheckCheckIcon data-icon="inline-start" />
          )}
          Concluir revisão
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Concluir a revisão?</AlertDialogTitle>
          <AlertDialogDescription>
            {hasGlosas
              ? 'As glosas serão notificadas ao hospital, que pode aceitar ou contestar cada uma.'
              : 'Sem glosas, a conta será finalizada.'}
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancelar</AlertDialogCancel>
          <AlertDialogAction
            onClick={() => {
              complete.mutate(undefined, {
                onSuccess: () => toast.success('Revisão concluída.'),
                onError: (error) => toast.error(errorMessage(error)),
              })
            }}
          >
            Concluir
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

/** A API só mostra a conta a quem a assumiu: aqui o auditor pode assumir sem voltar à fila. */
function NotAssigned({ accountId }: { accountId: string }) {
  const claim = useClaim()
  return (
    <Alert>
      <UserRoundCheckIcon aria-hidden />
      <AlertTitle>Esta conta não está com você</AlertTitle>
      <AlertDescription className="flex flex-col items-start gap-3">
        <p>Para ver os itens e decidir as ocorrências, assuma a conta.</p>
        <Button
          size="sm"
          disabled={claim.isPending}
          onClick={() => {
            claim.mutate(accountId, { onError: (error) => toast.error(errorMessage(error)) })
          }}
        >
          {claim.isPending && <Spinner data-icon="inline-start" />}
          Assumir a conta
        </Button>
      </AlertDescription>
    </Alert>
  )
}

export function AccountPage() {
  const { accountId = '' } = useParams()
  const me = usePrincipal().username
  const query = useAccount(accountId)

  const back = (
    <Button variant="ghost" size="sm" asChild className="self-start">
      <Link to={QUEUE_PATH}>
        <ArrowLeftIcon data-icon="inline-start" />
        Fila
      </Link>
    </Button>
  )

  if (query.isError) {
    const error = query.error
    return (
      <div className="flex flex-col gap-4">
        {back}
        {error instanceof ApiError && error.status === 403 ? (
          <NotAssigned accountId={accountId} />
        ) : (
          <ErrorAlert error={error} title="Não foi possível abrir a conta" />
        )}
      </div>
    )
  }
  const account = query.data
  if (!account) {
    return (
      <div className="flex flex-col gap-4" aria-label="Carregando a conta">
        {back}
        <Skeleton className="h-40 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    )
  }

  const decidable = canDecide(account, me)
  const blocker = completeReviewBlocker(account, me)
  const open = openFindings(account).length
  const mine = account.assigned_auditor === me
  const replyable = canReply(account, me)
  const contested = contestedGlosas(account)
  const openContestations = contested.filter((g) => g.status === 'CONTESTED').length
  const aiOpen = account.findings.filter((f) => f.source === 'AI' && f.status === 'OPEN').length

  return (
    <div className="flex flex-col gap-4">
      {back}
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            Conta {account.external_id}
            <Badge variant="outline">{ACCOUNT_STATUS[account.status]}</Badge>
            {aiOpen > 0 && (
              <Badge variant="secondary">
                <BotIcon data-icon="inline-start" />
                {aiOpen === 1 ? '1 sugestão da IA' : `${aiOpen} sugestões da IA`}
              </Badge>
            )}
          </CardTitle>
          <CardAction>
            <Badge variant={mine ? 'default' : 'secondary'}>
              {mine
                ? 'Com você'
                : account.assigned_auditor
                  ? `Com ${account.assigned_auditor}`
                  : 'Sem responsável'}
            </Badge>
          </CardAction>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <Summary account={account} />
          {mine && (account.status === 'PENDING_REVIEW' || account.status === 'CONTESTED') && (
            <div className="flex flex-wrap items-center gap-2">
              {account.status === 'PENDING_REVIEW' && (
                <CompleteReviewButton account={account} blocker={blocker} />
              )}
              <ReleaseButton accountId={account.id} />
              {account.status === 'PENDING_REVIEW' && blocker && (
                <span className="text-sm text-muted-foreground">{blocker}</span>
              )}
            </div>
          )}
          {account.status === 'CONTESTED' && (
            <p className="text-sm text-muted-foreground">
              {openContestations === 1
                ? 'O hospital contestou 1 glosa.'
                : `O hospital contestou ${openContestations} glosas.`}{' '}
              {replyable
                ? 'Responda na aba Contestações. Quando todas as glosas estiverem resolvidas, a conta é finalizada.'
                : 'Assuma a conta para responder.'}
            </p>
          )}
        </CardContent>
      </Card>

      <Tabs defaultValue={account.status === 'CONTESTED' ? 'contestations' : 'findings'}>
        <TabsList className="flex-wrap">
          <TabsTrigger value="findings">
            Ocorrências {open > 0 ? `(${openLabel(open)})` : `(${account.findings.length})`}
          </TabsTrigger>
          <TabsTrigger value="items">Itens ({account.items.length})</TabsTrigger>
          <TabsTrigger value="glosas">Glosas ({account.glosas.length})</TabsTrigger>
          {contested.length > 0 && (
            <TabsTrigger value="contestations">
              Contestações{' '}
              {openContestations > 0
                ? `(${openLabel(openContestations)})`
                : `(${contested.length})`}
            </TabsTrigger>
          )}
          <TabsTrigger value="documents">
            Documentos ({asDocuments(account.documents).length})
          </TabsTrigger>
        </TabsList>
        <TabsContent value="findings" className="pt-2">
          <FindingsPanel account={account} decidable={decidable} />
        </TabsContent>
        <TabsContent value="items" className="pt-2">
          <ItemsTable account={account} />
        </TabsContent>
        <TabsContent value="glosas" className="pt-2">
          <GlosasPanel account={account} decidable={decidable} />
        </TabsContent>
        <TabsContent value="contestations" className="pt-2">
          <ContestationsPanel account={account} canReply={replyable} />
        </TabsContent>
        <TabsContent value="documents" className="pt-2">
          <DocumentsPanel account={account} />
        </TabsContent>
      </Tabs>
    </div>
  )
}
