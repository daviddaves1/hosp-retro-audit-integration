import { DownloadIcon } from 'lucide-react'
import { toast } from 'sonner'

import { errorMessage } from '@/api/errors'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { ITEM_CATEGORY } from '@/domain/labels'
import { formatMoney } from '@/lib/format'

import { useResult } from './api'
import { saveResult } from './export'

/** Resultado consolidado (RF17): o que o hospital usa para gerar o XML TISS já ajustado. */
export function ResultCard({ accountId }: { accountId: string }) {
  const result = useResult(accountId, true)
  const data = result.data

  const download = (format: 'json' | 'csv') => {
    if (!data) return
    try {
      saveResult(data, format)
    } catch (error) {
      toast.error(errorMessage(error))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Resultado consolidado</CardTitle>
        <CardDescription>
          Valores por item depois das glosas, para gerar o XML TISS já ajustado.
        </CardDescription>
        <CardAction className="flex gap-2">
          <Button
            size="sm"
            variant="outline"
            disabled={!data}
            onClick={() => {
              download('json')
            }}
          >
            <DownloadIcon data-icon="inline-start" />
            JSON
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={!data}
            onClick={() => {
              download('csv')
            }}
          >
            <DownloadIcon data-icon="inline-start" />
            CSV
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-4">
        {result.isError && (
          <ErrorAlert error={result.error} title="Não foi possível carregar o resultado" />
        )}
        {result.isPending && (
          <Skeleton className="h-32 w-full" aria-label="Carregando o resultado" />
        )}
        {data && (
          <>
            <dl className="grid grid-cols-1 gap-3 text-sm sm:grid-cols-3">
              {(
                [
                  ['Cobrado', data.total_billed],
                  ['Glosado', data.total_glosa],
                  ['Aprovado', data.total_approved],
                ] as const
              ).map(([label, value]) => (
                <div key={label} className="rounded-lg border p-3">
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="text-lg font-semibold tabular-nums">{formatMoney(value)}</dd>
                </div>
              ))}
            </dl>
            <p className="text-sm text-muted-foreground">
              Honorários fora do total: cobrado {formatMoney(data.fees_billed)}, glosado{' '}
              {formatMoney(data.fees_glosa)}, aprovado {formatMoney(data.fees_approved)}.
              {Number(data.account_level_glosa) > 0 &&
                ` Glosa da conta inteira: ${formatMoney(data.account_level_glosa)}.`}
            </p>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead className="text-right">Seq.</TableHead>
                  <TableHead>Código</TableHead>
                  <TableHead>Categoria</TableHead>
                  <TableHead className="text-right">Cobrado</TableHead>
                  <TableHead className="text-right">Glosado</TableHead>
                  <TableHead className="text-right">Aprovado</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.lines.map((line) => (
                  <TableRow key={line.item_id}>
                    <TableCell className="text-right tabular-nums">{line.seq}</TableCell>
                    <TableCell className="font-mono text-xs">{line.code}</TableCell>
                    <TableCell>
                      <span className="flex flex-wrap items-center gap-1">
                        {ITEM_CATEGORY[line.category]}
                        {!line.counts_in_total && <Badge variant="outline">fora do total</Badge>}
                      </span>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {formatMoney(line.billed)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {Number(line.glosa) > 0 ? formatMoney(line.glosa) : '—'}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {formatMoney(line.approved)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </>
        )}
      </CardContent>
    </Card>
  )
}
