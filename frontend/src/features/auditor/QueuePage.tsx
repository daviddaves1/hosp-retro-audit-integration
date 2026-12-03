import { useState } from 'react'
import { useNavigate } from 'react-router'
import { toast } from 'sonner'

import type { QueueEntry } from '@/api/types'
import { usePrincipal } from '@/auth/context'
import { errorMessage } from '@/api/errors'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { ACCOUNT_STATUS } from '@/domain/labels'
import { formatMoney } from '@/lib/format'

import { QUEUE_PAGE_SIZE, useClaim, useQueue } from './api'
import { DeadlineBadge } from './DeadlineBadge'
import { accountPath } from './rules'

function QueueAction({ entry, me }: { entry: QueueEntry; me: string }) {
  const navigate = useNavigate()
  const claim = useClaim()
  if (entry.assigned_auditor === me) {
    return (
      <Button
        size="sm"
        variant="outline"
        onClick={() => void navigate(accountPath(entry.account_id))}
      >
        Abrir
      </Button>
    )
  }
  if (entry.assigned_auditor) {
    return <span className="text-sm text-muted-foreground">Com {entry.assigned_auditor}</span>
  }
  return (
    <Button
      size="sm"
      disabled={claim.isPending}
      onClick={() => {
        claim.mutate(entry.account_id, {
          onSuccess: () => void navigate(accountPath(entry.account_id)),
          onError: (error) => toast.error(errorMessage(error)),
        })
      }}
    >
      {claim.isPending && <Spinner data-icon="inline-start" />}
      Assumir
    </Button>
  )
}

export function QueuePage() {
  const me = usePrincipal().username
  const [scope, setScope] = useState<'all' | 'mine'>('all')
  const queue = useQueue(scope === 'mine')

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          Prazo de pagamento mais próximo primeiro; no mesmo prazo, o maior valor.
        </p>
        <ToggleGroup
          type="single"
          variant="outline"
          value={scope}
          onValueChange={(value) => {
            if (value === 'all' || value === 'mine') setScope(value)
          }}
          aria-label="Contas exibidas"
        >
          <ToggleGroupItem value="all">Disponíveis e minhas</ToggleGroupItem>
          <ToggleGroupItem value="mine">Só minhas</ToggleGroupItem>
        </ToggleGroup>
      </div>

      {queue.isError && <ErrorAlert error={queue.error} title="Não foi possível carregar a fila" />}
      {queue.isPending && (
        <div className="flex flex-col gap-2" aria-label="Carregando a fila">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      )}
      {queue.data?.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhuma conta na fila</EmptyTitle>
            <EmptyDescription>
              {scope === 'mine'
                ? 'Você não está com nenhuma conta agora.'
                : 'Não há contas aguardando revisão.'}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {queue.data && queue.data.length > 0 && (
        <Table>
          <TableCaption>
            {queue.data.length === QUEUE_PAGE_SIZE
              ? `Mostrando as ${QUEUE_PAGE_SIZE} primeiras contas da fila.`
              : `${queue.data.length} ${queue.data.length === 1 ? 'conta' : 'contas'} na fila.`}
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>Prazo de pagamento</TableHead>
              <TableHead className="text-right">Valor</TableHead>
              <TableHead>Hospital</TableHead>
              <TableHead>Conta / guia</TableHead>
              <TableHead>Situação</TableHead>
              <TableHead className="text-right">Ocorrências abertas</TableHead>
              <TableHead className="text-right">Contestações</TableHead>
              <TableHead>
                <span className="sr-only">Ação</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {queue.data.map((entry) => (
              <TableRow key={entry.account_id}>
                <TableCell>
                  <DeadlineBadge deadline={entry.payment_deadline} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {formatMoney(entry.total_billed)}
                </TableCell>
                <TableCell>{entry.hospital_code}</TableCell>
                <TableCell>
                  <div className="flex flex-col">
                    <span>{entry.external_id}</span>
                    <span className="text-xs text-muted-foreground">Guia {entry.guide_number}</span>
                  </div>
                </TableCell>
                <TableCell>
                  <Badge variant={entry.status === 'CONTESTED' ? 'secondary' : 'outline'}>
                    {ACCOUNT_STATUS[entry.status]}
                  </Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">{entry.open_findings}</TableCell>
                <TableCell className="text-right tabular-nums">{entry.contested_glosas}</TableCell>
                <TableCell className="text-right">
                  <QueueAction entry={entry} me={me} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}
