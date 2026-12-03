import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Skeleton } from '@/components/ui/skeleton'
import { Spinner } from '@/components/ui/spinner'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDateTime } from '@/lib/format'

import { useDeadJobs, useRetryJob } from './api'
import type { DeadJob } from './types'

const KINDS: Record<string, string> = {
  PRE_AUDIT: 'Pré-auditoria',
  DELIVER_NOTIFICATION: 'Notificação ao hospital',
  DEADLINE_SCAN: 'Varredura de prazos',
}

function RetryButton({ job }: { job: DeadJob }) {
  const retry = useRetryJob()
  return (
    <Button
      size="sm"
      variant="outline"
      disabled={retry.isPending}
      onClick={() => {
        retry.mutate(job.id, {
          onSuccess: () => toast.success(`Trabalho ${String(job.id)} reenfileirado.`),
          onError: (error) => toast.error(errorMessage(error)),
        })
      }}
    >
      {retry.isPending && <Spinner data-icon="inline-start" />}
      Reprocessar
    </Button>
  )
}

/** Trabalhos que esgotaram as tentativas (contingência do worker). */
export function DeadJobsPage() {
  const jobs = useDeadJobs()
  return (
    <section className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Depois de corrigir a causa (ex.: webhook do hospital fora do ar), reprocesse: o trabalho
        volta para a fila com as tentativas zeradas.
      </p>
      {jobs.isError && (
        <ErrorAlert error={jobs.error} title="Não foi possível carregar os trabalhos" />
      )}
      {jobs.isPending && <Skeleton className="h-40 w-full" />}
      {jobs.data?.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhum trabalho com falha</EmptyTitle>
            <EmptyDescription>Tudo o que o worker recebeu foi processado.</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {jobs.data && jobs.data.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="text-right">#</TableHead>
              <TableHead>Tipo</TableHead>
              <TableHead className="text-right">Tentativas</TableHead>
              <TableHead>Último erro</TableHead>
              <TableHead>Atualizado</TableHead>
              <TableHead>
                <span className="sr-only">Ação</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {jobs.data.map((job) => (
              <TableRow key={job.id}>
                <TableCell className="text-right tabular-nums">{job.id}</TableCell>
                <TableCell>{KINDS[job.kind] ?? job.kind}</TableCell>
                <TableCell className="text-right tabular-nums">{job.attempts}</TableCell>
                <TableCell className="max-w-96">
                  <span className="line-clamp-3 font-mono text-xs">{job.last_error ?? '—'}</span>
                </TableCell>
                <TableCell className="text-sm whitespace-nowrap">
                  {formatDateTime(job.updated_at)}
                </TableCell>
                <TableCell>
                  <RetryButton job={job} />
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </section>
  )
}
