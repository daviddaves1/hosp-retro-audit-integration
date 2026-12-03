import { formatDate, formatMoney, formatNumber } from '@/lib/format'

import { evidenceLabel, evidenceText, isMoneyField } from './evidence'

type Json = unknown

const ISO_DATE = /^\d{4}-\d{2}-\d{2}$/

function Scalar({ name, value }: { name: string; value: Json }) {
  if (value === null || value === undefined || value === '') return <>—</>
  if (typeof value === 'boolean') return <>{value ? 'Sim' : 'Não'}</>
  if (typeof value === 'number') return <>{formatNumber(value)}</>
  if (isMoneyField(name, value)) return <>{formatMoney(value)}</>
  if (typeof value === 'string')
    return <>{ISO_DATE.test(value) ? formatDate(value) : evidenceText(value)}</>
  return <>{JSON.stringify(value)}</>
}

function isRecord(value: Json): value is Record<string, Json> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/** Lista de objetos (ex.: itens envolvidos) vira uma tabela compacta. */
function RecordTable({ rows }: { rows: Record<string, Json>[] }) {
  const columns = [...new Set(rows.flatMap((r) => Object.keys(r)))]
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-xs">
        <thead>
          <tr className="text-left text-muted-foreground">
            {columns.map((c) => (
              <th key={c} className="px-2 py-1 font-medium">
                {evidenceLabel(c)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i} className="border-t">
              {columns.map((c) => (
                <td key={c} className="px-2 py-1 align-top">
                  <Value name={c} value={row[c]} depth={2} />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Value({ name, value, depth }: { name: string; value: Json; depth: number }) {
  if (Array.isArray(value)) {
    if (value.length === 0) return <>—</>
    if (value.every(isRecord) && depth < 3) return <RecordTable rows={value} />
    return (
      <>
        {value.map((v) => (typeof v === 'string' ? evidenceText(v) : JSON.stringify(v))).join(', ')}
      </>
    )
  }
  if (isRecord(value)) {
    return depth < 3 ? <Fields data={value} depth={depth + 1} /> : <>{JSON.stringify(value)}</>
  }
  return <Scalar name={name} value={value} />
}

function Fields({ data, depth }: { data: Record<string, Json>; depth: number }) {
  return (
    <dl className="grid grid-cols-[minmax(8rem,auto)_1fr] gap-x-4 gap-y-1 text-sm">
      {Object.entries(data).map(([key, value]) => (
        <div key={key} className="contents">
          <dt className="text-muted-foreground">{evidenceLabel(key)}</dt>
          <dd className="min-w-0">
            <Value name={key} value={value} depth={depth} />
          </dd>
        </div>
      ))}
    </dl>
  )
}

/** Evidência numérica da ocorrência em formato legível (RNF11). */
export function EvidenceView({ evidence }: { evidence: Record<string, Json> }) {
  if (Object.keys(evidence).length === 0) {
    return <p className="text-sm text-muted-foreground">Sem evidência adicional.</p>
  }
  return <Fields data={evidence} depth={0} />
}
