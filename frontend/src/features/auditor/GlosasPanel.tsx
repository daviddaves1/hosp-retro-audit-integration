import { PlusIcon } from 'lucide-react'
import { useState } from 'react'

import type { AccountDetail } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/empty'
import {
  Table,
  TableBody,
  TableCell,
  TableFooter,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { GLOSA_ORIGIN, GLOSA_STATUS, GLOSA_TYPE } from '@/domain/labels'
import { formatDateTime, formatMoney } from '@/lib/format'

import { ManualGlosaDialog } from './ManualGlosaDialog'

export function GlosasPanel({
  account,
  decidable,
}: {
  account: AccountDetail
  decidable: boolean
}) {
  const [creating, setCreating] = useState(false)
  const items = new Map(account.items.map((i) => [i.id, i]))
  const total = account.glosas
    .filter((g) => g.status !== 'REVERSED')
    .reduce((sum, g) => sum + Number(g.amount), 0)

  return (
    <div className="flex flex-col gap-3">
      {decidable && (
        <div className="flex justify-end">
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setCreating(true)
            }}
          >
            <PlusIcon data-icon="inline-start" />
            Glosa manual
          </Button>
        </div>
      )}
      {account.glosas.length === 0 ? (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>Nenhuma glosa</EmptyTitle>
            <EmptyDescription>
              Glosas aparecem aqui quando uma regra fatal dispara, quando você confirma uma
              ocorrência ou cria uma glosa manual.
            </EmptyDescription>
          </EmptyHeader>
        </Empty>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Item</TableHead>
              <TableHead>Origem</TableHead>
              <TableHead>Tipo</TableHead>
              <TableHead>Motivo</TableHead>
              <TableHead>Situação</TableHead>
              <TableHead className="text-right">Valor</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {account.glosas.map((glosa) => {
              const item = glosa.item_id ? items.get(glosa.item_id) : undefined
              return (
                <TableRow key={glosa.id}>
                  <TableCell>{item ? `${item.seq} · ${item.code}` : 'Conta'}</TableCell>
                  <TableCell>
                    {GLOSA_ORIGIN[glosa.origin]}
                    <span className="block text-xs text-muted-foreground">
                      {glosa.created_by} · {formatDateTime(glosa.created_at)}
                    </span>
                  </TableCell>
                  <TableCell>{GLOSA_TYPE[glosa.glosa_type]}</TableCell>
                  <TableCell className="max-w-96">
                    <span className="line-clamp-3 text-sm">{glosa.reason}</span>
                  </TableCell>
                  <TableCell>
                    <Badge variant={glosa.status === 'CONTESTED' ? 'default' : 'outline'}>
                      {GLOSA_STATUS[glosa.status]}
                    </Badge>
                    {glosa.contestations.length > 0 && (
                      <span className="block text-xs text-muted-foreground">
                        {glosa.contestations.length} contestação(ões)
                      </span>
                    )}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {formatMoney(glosa.amount)}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
          <TableFooter>
            <TableRow>
              <TableCell colSpan={5}>Total glosado (sem as revertidas)</TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(total)}</TableCell>
            </TableRow>
          </TableFooter>
        </Table>
      )}
      {creating && (
        <ManualGlosaDialog
          account={account}
          onClose={() => {
            setCreating(false)
          }}
        />
      )}
    </div>
  )
}
