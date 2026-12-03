import { ArrowDownIcon, ArrowUpIcon, EqualIcon } from 'lucide-react'
import { useState } from 'react'

import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Field, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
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
import { ACCOUNT_STATUS, FINDING_STATUS, GLOSA_TYPE } from '@/domain/labels'
import { formatDuration, formatMoney, formatNumber } from '@/lib/format'

import { useComparison, useSummary } from './api'
import { BaselineDialog } from './BaselineDialog'
import { todayIso } from './governance'
import { MeterList } from './MeterList'
import type { ComparisonRow, Summary } from './types'

const PRESETS = { '30': 30, '90': 90, '365': 365 } as const
type Preset = keyof typeof PRESETS

function daysBefore(iso: string, days: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  const date = new Date(Date.UTC(y ?? 0, (m ?? 1) - 1, d ?? 1))
  date.setUTCDate(date.getUTCDate() - days + 1)
  return date.toISOString().slice(0, 10)
}

function label<T extends string>(map: Record<T, string>, key: string): string {
  return (map as Record<string, string>)[key] ?? key
}

function days(value: number | null): string {
  return formatDuration(value)
}

function StatTile({ title, value, note }: { title: string; value: string; note?: string }) {
  return (
    <Card size="sm">
      <CardHeader>
        <CardDescription>{title}</CardDescription>
        <CardTitle className="text-2xl font-semibold">{value}</CardTitle>
      </CardHeader>
      {note && <CardContent className="text-xs text-muted-foreground">{note}</CardContent>}
    </Card>
  )
}

/** Nas três métricas da comparação, menor é melhor (glosa e tempos). */
function Delta({ row }: { row: ComparisonRow }) {
  if (row.delta === null) return <span className="text-muted-foreground">—</span>
  const sign = row.delta > 0 ? '+' : row.delta < 0 ? '-' : ''
  const text =
    row.metric === 'glosa_rate_pct'
      ? `${row.delta > 0 ? '+' : ''}${formatNumber(row.delta)} p.p.`
      : `${sign}${formatDuration(Math.abs(row.delta))}`
  if (row.delta === 0) {
    return (
      <Badge variant="outline">
        <EqualIcon data-icon="inline-start" />
        {text} · igual
      </Badge>
    )
  }
  const better = row.delta < 0
  return (
    <Badge variant={better ? 'secondary' : 'destructive'}>
      {better ? (
        <ArrowDownIcon data-icon="inline-start" />
      ) : (
        <ArrowUpIcon data-icon="inline-start" />
      )}
      {text} · {better ? 'melhor' : 'pior'}
    </Badge>
  )
}

function Comparison({ rows }: { rows: ComparisonRow[] }) {
  const [editing, setEditing] = useState<ComparisonRow | null>(null)
  const format = (row: ComparisonRow, v: number | null) =>
    v === null ? '—' : row.metric === 'glosa_rate_pct' ? `${formatNumber(v)}%` : days(v)
  return (
    <>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Métrica</TableHead>
            <TableHead className="text-right">Processo manual</TableHead>
            <TableHead className="text-right">Com o HospAudit</TableHead>
            <TableHead>Diferença</TableHead>
            <TableHead>
              <span className="sr-only">Ação</span>
            </TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow key={row.metric}>
              <TableCell className="max-w-72 whitespace-normal">{row.label}</TableCell>
              <TableCell className="text-right tabular-nums">
                {format(row, row.baseline)}
                {row.baseline_source && (
                  <span className="block text-xs text-muted-foreground">{row.baseline_source}</span>
                )}
              </TableCell>
              <TableCell className="text-right tabular-nums">{format(row, row.current)}</TableCell>
              <TableCell>
                <Delta row={row} />
              </TableCell>
              <TableCell>
                <Button
                  size="sm"
                  variant="outline"
                  aria-label={`${row.baseline === null ? 'Definir linha de base' : 'Alterar linha de base'}: ${row.label}`}
                  onClick={() => {
                    setEditing(row)
                  }}
                >
                  {row.baseline === null ? 'Definir linha de base' : 'Alterar'}
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {editing && (
        <BaselineDialog
          row={editing}
          onClose={() => {
            setEditing(null)
          }}
        />
      )}
    </>
  )
}

function SummaryView({ summary }: { summary: Summary }) {
  const { accounts, billing, times_days: times } = summary
  const byType = Object.entries(billing.by_type)
  const ai = Object.entries(summary.ai_suggestions)
  const aiDecided =
    (summary.ai_suggestions.CONFIRMED ?? 0) + (summary.ai_suggestions.DISMISSED ?? 0)
  const aiAcceptance =
    aiDecided > 0
      ? `${formatNumber(Math.round(((summary.ai_suggestions.CONFIRMED ?? 0) / aiDecided) * 1000) / 10)}% confirmadas pelo auditor`
      : undefined
  return (
    <div className="flex flex-col gap-6">
      <div className="grid gap-4 lg:grid-cols-[minmax(14rem,auto)_1fr]">
        <Card>
          <CardHeader>
            <CardDescription>Taxa de glosa efetiva</CardDescription>
            <CardTitle className="text-5xl font-semibold">
              {billing.glosa_rate_pct === null ? '—' : `${formatNumber(billing.glosa_rate_pct)}%`}
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm text-muted-foreground">
            {formatMoney(billing.total_glosa_effective)} de {formatMoney(billing.total_billed)}{' '}
            cobrados
          </CardContent>
        </Card>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <StatTile title="Contas recebidas" value={formatNumber(accounts.received)} />
          <StatTile
            title="Rejeitadas na entrada"
            value={formatNumber(accounts.rejected_on_ingestion)}
          />
          <StatTile title="Total cobrado" value={formatMoney(billing.total_billed)} />
          <StatTile
            title="Revertido após contestação"
            value={formatMoney(billing.glosa_reversed_after_contestation)}
          />
        </div>
      </div>

      <section aria-labelledby="tempos" className="flex flex-col gap-3">
        <h2 id="tempos" className="font-medium">
          Tempos médios
        </h2>
        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <StatTile title="Entrada até pré-auditoria" value={days(times.received_to_pre_audit)} />
          <StatTile title="Duração da revisão" value={days(times.review_duration)} />
          <StatTile title="Fechamento até resultado" value={days(times.closing_to_finalized)} />
          <StatTile title="Fechamento até pagamento" value={days(times.closing_to_payment)} />
        </div>
      </section>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Glosa por tipo</CardTitle>
            <CardDescription>Valor glosado (efetivo) no período</CardDescription>
          </CardHeader>
          <CardContent>
            {byType.length === 0 ? (
              <p className="text-sm text-muted-foreground">Sem glosas no período.</p>
            ) : (
              <MeterList
                label="Glosa por tipo"
                rows={byType.map(([type, v]) => ({
                  key: type,
                  name: `${label(GLOSA_TYPE, type)} (${formatNumber(v.count)})`,
                  value: Number(v.amount),
                  display: formatMoney(v.amount),
                }))}
              />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Sugestões da IA</CardTitle>
            <CardDescription>{aiAcceptance ?? 'Por situação da sugestão'}</CardDescription>
          </CardHeader>
          <CardContent>
            {ai.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nenhuma sugestão no período.</p>
            ) : (
              <MeterList
                label="Sugestões da IA por situação"
                rows={ai.map(([status, n]) => ({
                  key: status,
                  name: label(FINDING_STATUS, status),
                  value: n,
                  display: formatNumber(n),
                }))}
              />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Regras que mais glosam</CardTitle>
          </CardHeader>
          <CardContent>
            {summary.top_glosa_rules.length === 0 ? (
              <p className="text-sm text-muted-foreground">Sem glosas no período.</p>
            ) : (
              <MeterList
                label="Regras que mais glosam"
                rows={summary.top_glosa_rules.map((r) => ({
                  key: r.rule_code,
                  name: r.rule_code,
                  value: Number(r.amount),
                  display: `${formatMoney(r.amount)} · ${formatNumber(r.count)}`,
                }))}
              />
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Decisões por auditor</CardTitle>
          </CardHeader>
          <CardContent>
            {summary.decisions_per_auditor.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nenhuma decisão no período.</p>
            ) : (
              <MeterList
                label="Decisões por auditor"
                rows={summary.decisions_per_auditor.map((r) => ({
                  key: r.auditor,
                  name: r.auditor,
                  value: r.decisions,
                  display: formatNumber(r.decisions),
                }))}
              />
            )}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Contas por situação</CardTitle>
        </CardHeader>
        <CardContent>
          <MeterList
            label="Contas por situação"
            rows={Object.entries(accounts.by_status).map(([status, n]) => ({
              key: status,
              name: label(ACCOUNT_STATUS, status),
              value: n,
              display: formatNumber(n),
            }))}
          />
        </CardContent>
      </Card>
    </div>
  )
}

/** Indicadores da auditoria (RF20) e comparação com o processo manual (RF21). */
export function IndicatorsPage() {
  const today = todayIso()
  const [preset, setPreset] = useState<Preset | ''>('90')
  const [start, setStart] = useState(daysBefore(today, PRESETS['90']))
  const [end, setEnd] = useState(today)
  const valid = start !== '' && end !== '' && start <= end
  const summary = useSummary(start, end, valid)
  const comparison = useComparison(start, end, valid)

  return (
    <section className="flex flex-col gap-6">
      <div className="flex flex-wrap items-end gap-3">
        <ToggleGroup
          type="single"
          variant="outline"
          value={preset}
          aria-label="Período"
          onValueChange={(v) => {
            if (v === '30' || v === '90' || v === '365') {
              setPreset(v)
              setStart(daysBefore(today, PRESETS[v]))
              setEnd(today)
            }
          }}
        >
          <ToggleGroupItem value="30">30 dias</ToggleGroupItem>
          <ToggleGroupItem value="90">90 dias</ToggleGroupItem>
          <ToggleGroupItem value="365">12 meses</ToggleGroupItem>
        </ToggleGroup>
        <Field className="w-40">
          <FieldLabel htmlFor="period-start">De</FieldLabel>
          <Input
            id="period-start"
            type="date"
            value={start}
            max={end}
            onChange={(e) => {
              setStart(e.target.value)
              setPreset('')
            }}
          />
        </Field>
        <Field className="w-40">
          <FieldLabel htmlFor="period-end">Até</FieldLabel>
          <Input
            id="period-end"
            type="date"
            value={end}
            min={start}
            onChange={(e) => {
              setEnd(e.target.value)
              setPreset('')
            }}
          />
        </Field>
      </div>

      {!valid && <p className="text-sm text-destructive">Escolha um período válido.</p>}
      {summary.isError && (
        <ErrorAlert error={summary.error} title="Não foi possível carregar os indicadores" />
      )}
      {valid && summary.isPending && <Skeleton className="h-72 w-full" />}
      {summary.data && <SummaryView summary={summary.data} />}

      <Card>
        <CardHeader>
          <CardTitle>Comparação com o processo manual</CardTitle>
          <CardDescription>
            Linha de base registrada pelo gestor e o valor do período escolhido (RF21).
          </CardDescription>
        </CardHeader>
        <CardContent>
          {comparison.isError && (
            <ErrorAlert error={comparison.error} title="Não foi possível carregar a comparação" />
          )}
          {valid && comparison.isPending && <Skeleton className="h-32 w-full" />}
          {comparison.data && <Comparison rows={comparison.data} />}
        </CardContent>
      </Card>
    </section>
  )
}
