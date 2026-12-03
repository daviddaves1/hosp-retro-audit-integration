import { CheckCheckIcon } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { ACCOUNT_STATUS } from '@/domain/labels'
import { formatDateTime } from '@/lib/format'

import { useAckNotification, useNotifications } from './api'
import { NOTIFICATION_EVENT, providerAccountPath, type ProviderNotification } from './rules'

function AckButton({ ids, label, all }: { ids: string[]; label: string; all?: boolean }) {
  const ack = useAckNotification()
  return (
    <Button
      size="sm"
      variant={all ? 'default' : 'outline'}
      aria-label={label}
      disabled={ack.isPending}
      onClick={() => {
        ack.mutate(ids, {
          onSuccess: () => {
            if (all) toast.success('Notificações marcadas como lidas.')
          },
          onError: (error) => toast.error(errorMessage(error)),
        })
      }}
    >
      {all && <CheckCheckIcon data-icon="inline-start" />}
      {all ? 'Marcar todas como lidas' : 'Marcar como lida'}
    </Button>
  )
}

function eventLabel(n: ProviderNotification): string {
  return NOTIFICATION_EVENT[n.event] ?? n.event
}

/** Notificações da conta (alternativa ao webhook): o detalhe fica na conta, pela API autenticada. */
export function NotificationsPage() {
  const [pendingOnly, setPendingOnly] = useState(true)
  const notifications = useNotifications(pendingOnly)
  // A mais recente primeiro (a API devolve na ordem de criação).
  const rows = [...(notifications.data ?? [])].reverse()

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ToggleGroup
          type="single"
          variant="outline"
          value={pendingOnly ? 'pending' : 'all'}
          onValueChange={(value) => {
            if (value) setPendingOnly(value === 'pending')
          }}
          aria-label="Notificações exibidas"
        >
          <ToggleGroupItem value="pending">Não lidas</ToggleGroupItem>
          <ToggleGroupItem value="all">Todas</ToggleGroupItem>
        </ToggleGroup>
        {pendingOnly && rows.length > 1 && (
          <AckButton ids={rows.map((n) => n.id)} label="Marcar todas como lidas" all />
        )}
      </div>

      {notifications.isError && (
        <ErrorAlert error={notifications.error} title="Não foi possível carregar as notificações" />
      )}
      {notifications.isPending && (
        <div className="flex flex-col gap-2" aria-label="Carregando as notificações">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      )}
      {notifications.isSuccess && rows.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>
              {pendingOnly ? 'Nenhuma notificação nova' : 'Nenhuma notificação'}
            </EmptyTitle>
            <EmptyDescription>
              Avisamos aqui quando a auditoria glosa, responde a uma contestação ou finaliza uma
              conta.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {rows.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Quando</TableHead>
              <TableHead>Evento</TableHead>
              <TableHead>Conta</TableHead>
              <TableHead>Situação no aviso</TableHead>
              <TableHead>
                <span className="sr-only">Ações</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((n) => (
              <TableRow key={n.id}>
                <TableCell className="tabular-nums">{formatDateTime(n.at)}</TableCell>
                <TableCell>
                  <Badge variant={n.event === 'GLOSAS_NOTIFIED' ? 'default' : 'secondary'}>
                    {eventLabel(n)}
                  </Badge>
                </TableCell>
                <TableCell>
                  <Link
                    to={providerAccountPath(n.account_id)}
                    className="underline-offset-2 hover:underline"
                  >
                    {n.external_id}
                  </Link>
                </TableCell>
                <TableCell>{ACCOUNT_STATUS[n.status]}</TableCell>
                <TableCell className="text-right">
                  {pendingOnly && (
                    <AckButton
                      ids={[n.id]}
                      label={`Marcar como lida: ${eventLabel(n)}, conta ${n.external_id}`}
                    />
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}
