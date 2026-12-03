import { useState } from 'react'
import { Link } from 'react-router'

import type { AccountStatus } from '@/api/types'
import { usePrincipal } from '@/auth/context'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import { Field, FieldLabel } from '@/components/ui/field'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ACCOUNT_STATUS } from '@/domain/labels'
import { DeadlineBadge } from '@/features/auditor/DeadlineBadge'
import { formatDate, formatMoney } from '@/lib/format'

import { ACCOUNTS_PAGE_SIZE, useProviderAccounts } from './api'
import { glosaTotal, pendingGlosas, providerAccountPath } from './rules'

const ALL = 'ALL'
const STATUSES = Object.keys(ACCOUNT_STATUS) as AccountStatus[]

export function AccountsPage() {
  const hospital = usePrincipal().hospitalCode
  const [status, setStatus] = useState<AccountStatus | null>(null)
  const [page, setPage] = useState(0)
  const accounts = useProviderAccounts(status, page)
  const rows = accounts.data ?? []
  const hasNext = rows.length === ACCOUNTS_PAGE_SIZE

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Contas enviadas pelo hospital {hospital ?? ''}, da mais recente para a mais antiga.
        </p>
        <Field className="w-56">
          <FieldLabel htmlFor="status-filter">Situação</FieldLabel>
          <Select
            value={status ?? ALL}
            onValueChange={(value) => {
              setStatus(value === ALL ? null : (value as AccountStatus))
              setPage(0)
            }}
          >
            <SelectTrigger id="status-filter">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={ALL}>Todas</SelectItem>
              {STATUSES.map((s) => (
                <SelectItem key={s} value={s}>
                  {ACCOUNT_STATUS[s]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
      </div>

      {accounts.isError && (
        <ErrorAlert error={accounts.error} title="Não foi possível carregar as contas" />
      )}
      {accounts.isPending && (
        <div className="flex flex-col gap-2" aria-label="Carregando as contas">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      )}
      {accounts.isSuccess && rows.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhuma conta</EmptyTitle>
            <EmptyDescription>
              {page > 0
                ? 'Não há mais contas.'
                : status
                  ? `Nenhuma conta na situação "${ACCOUNT_STATUS[status]}".`
                  : 'O sistema do hospital ainda não enviou contas.'}
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}
      {rows.length > 0 && (
        <Table>
          <TableCaption>
            {page === 0 && !hasNext
              ? `${rows.length} ${rows.length === 1 ? 'conta' : 'contas'}.`
              : `Página ${page + 1}, ${rows.length} ${rows.length === 1 ? 'conta' : 'contas'}.`}
          </TableCaption>
          <TableHeader>
            <TableRow>
              <TableHead>Conta / guia</TableHead>
              <TableHead>Situação</TableHead>
              <TableHead className="text-right">Valor cobrado</TableHead>
              <TableHead className="text-right">Total das glosas</TableHead>
              <TableHead>Prazo de pagamento</TableHead>
              <TableHead>
                <span className="sr-only">Ação</span>
              </TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((account) => {
              const pending = pendingGlosas(account).length
              return (
                <TableRow key={account.id}>
                  <TableCell>
                    <div className="flex flex-col">
                      <span>{account.external_id}</span>
                      <span className="text-xs text-muted-foreground">
                        Guia {account.guide_number}
                      </span>
                    </div>
                  </TableCell>
                  <TableCell>
                    <div className="flex flex-wrap items-center gap-1">
                      <Badge variant="outline">{ACCOUNT_STATUS[account.status]}</Badge>
                      {pending > 0 && (
                        <Badge>
                          {pending === 1 ? '1 glosa a responder' : `${pending} glosas a responder`}
                        </Badge>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatMoney(account.total_billed)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {account.glosas.length > 0 ? formatMoney(glosaTotal(account)) : '—'}
                  </TableCell>
                  <TableCell>
                    {account.status === 'PAID' ? (
                      formatDate(account.payment_deadline)
                    ) : (
                      <DeadlineBadge deadline={account.payment_deadline} />
                    )}
                  </TableCell>
                  <TableCell className="text-right">
                    <Button size="sm" variant={pending > 0 ? 'default' : 'outline'} asChild>
                      <Link
                        to={providerAccountPath(account.id)}
                        aria-label={`Abrir a conta ${account.external_id}`}
                      >
                        {pending > 0 ? 'Responder' : 'Abrir'}
                      </Link>
                    </Button>
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      )}
      {(page > 0 || hasNext) && (
        <div className="flex items-center justify-end gap-2">
          <Button
            variant="outline"
            size="sm"
            disabled={page === 0 || accounts.isFetching}
            onClick={() => {
              setPage((p) => p - 1)
            }}
          >
            Anterior
          </Button>
          <Button
            variant="outline"
            size="sm"
            disabled={!hasNext || accounts.isFetching}
            onClick={() => {
              setPage((p) => p + 1)
            }}
          >
            Próxima
          </Button>
        </div>
      )}
    </section>
  )
}
