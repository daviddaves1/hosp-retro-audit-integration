import type { AccountDetail } from '@/api/types'
import { Badge } from '@/components/ui/badge'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { CLINICAL_PHASE, ITEM_CATEGORY } from '@/domain/labels'
import { formatDate, formatDateTime, formatMoney, formatNumber } from '@/lib/format'

export function ItemsTable({ account }: { account: AccountDetail }) {
  const openByItem = new Map<string, number>()
  for (const f of account.findings) {
    if (f.item_id && f.status === 'OPEN')
      openByItem.set(f.item_id, (openByItem.get(f.item_id) ?? 0) + 1)
  }
  const glosedItems = new Set(account.glosas.map((g) => g.item_id).filter(Boolean))

  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead className="text-right">Seq.</TableHead>
          <TableHead>Categoria</TableHead>
          <TableHead>Código</TableHead>
          <TableHead>Descrição</TableHead>
          <TableHead>Data</TableHead>
          <TableHead>Setor</TableHead>
          <TableHead>Fase</TableHead>
          <TableHead className="text-right">Qtd.</TableHead>
          <TableHead className="text-right">Unitário</TableHead>
          <TableHead className="text-right">Total</TableHead>
          <TableHead>
            <span className="sr-only">Marcadores</span>
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {account.items.map((item) => {
          const open = openByItem.get(item.id) ?? 0
          return (
            <TableRow key={item.id}>
              <TableCell className="text-right tabular-nums">{item.seq}</TableCell>
              <TableCell>{ITEM_CATEGORY[item.category]}</TableCell>
              <TableCell className="font-mono text-xs">{item.code}</TableCell>
              <TableCell className="max-w-72">
                <span className="line-clamp-2">{item.description}</span>
                {item.professional_role && (
                  <span className="text-xs text-muted-foreground">{item.professional_role}</span>
                )}
              </TableCell>
              <TableCell className="whitespace-nowrap">
                {item.performed_at
                  ? formatDateTime(item.performed_at)
                  : formatDate(item.performed_on)}
              </TableCell>
              <TableCell>{item.sector ?? '—'}</TableCell>
              <TableCell>
                {item.clinical_phase ? CLINICAL_PHASE[item.clinical_phase] : '—'}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {formatNumber(item.quantity)} {item.unit ?? ''}
              </TableCell>
              <TableCell className="text-right tabular-nums">
                {formatMoney(item.unit_price)}
              </TableCell>
              <TableCell className="text-right tabular-nums">{formatMoney(item.total)}</TableCell>
              <TableCell>
                <div className="flex gap-1">
                  {open > 0 && <Badge>{open === 1 ? '1 ocorrência' : `${open} ocorrências`}</Badge>}
                  {glosedItems.has(item.id) && <Badge variant="secondary">Glosado</Badge>}
                  {!item.counts_in_total && <Badge variant="outline">Fora do total</Badge>}
                </div>
              </TableCell>
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}
