import { ErrorAlert } from '@/components/common/ErrorAlert'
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
import { formatDateTime } from '@/lib/format'

import { useAlerts } from './api'

/** Alertas de prazo ainda não resolvidos, das contas livres e das que estão com o auditor. */
export function AlertsPage() {
  const alerts = useAlerts()

  if (alerts.isError)
    return <ErrorAlert error={alerts.error} title="Não foi possível carregar os alertas" />
  const data = alerts.data
  if (!data) return <Skeleton className="h-24 w-full" />
  if (data.length === 0) {
    return (
      <Empty>
        <EmptyHeader>
          <EmptyTitle>Nenhum alerta de prazo</EmptyTitle>
          <EmptyDescription>As contas da fila estão dentro do prazo de pagamento.</EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Quando</TableHead>
          <TableHead>Alerta</TableHead>
          <TableHead>Conta</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {data.map((alert) => (
          <TableRow key={`${alert.account_id ?? ''}-${alert.created_at ?? ''}-${alert.kind ?? ''}`}>
            <TableCell className="whitespace-nowrap">{formatDateTime(alert.created_at)}</TableCell>
            <TableCell>{alert.message}</TableCell>
            <TableCell className="font-mono text-xs text-muted-foreground">
              {alert.account_id?.slice(0, 8)}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}
