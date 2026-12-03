const BRL = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL' })
const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 4 })
const DATE_TIME = new Intl.DateTimeFormat('pt-BR', {
  dateStyle: 'short',
  timeStyle: 'short',
  timeZone: 'America/Sao_Paulo',
})

/** Valores monetários chegam da API como texto decimal ("4350.00"). */
export function formatMoney(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—'
  const n = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(n) ? BRL.format(n) : String(value)
}

export function formatNumber(value: string | number): string {
  const n = typeof value === 'number' ? value : Number(value)
  return Number.isFinite(n) ? NUMBER.format(n) : String(value)
}

/** Data sem hora ("2026-11-03"): formatada sem passar por fuso, para não virar o dia anterior. */
export function formatDate(value: string | null | undefined): string {
  if (!value) return '—'
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value)
  return match ? `${match[3]}/${match[2]}/${match[1]}` : value
}

/** Data e hora no fuso de Brasília. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : DATE_TIME.format(date)
}

/** Dias corridos de `today` até `deadline` (negativo = vencido). Datas sem hora, em UTC. */
export function daysUntil(deadline: string, today: Date = new Date()): number {
  const [y, m, d] = deadline.split('-').map(Number)
  const target = Date.UTC(y ?? 0, (m ?? 1) - 1, d ?? 1)
  const base = Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
  return Math.round((target - base) / 86_400_000)
}

const LIST = new Intl.ListFormat('pt-BR', { style: 'long', type: 'conjunction' })

/**
 * Duração em dias (número da API, ex.: 23.0597) por extenso e exata ao minuto:
 * "23 dias, 1 h e 26 min". Uma etapa de segundos aparece como "menos de 1 min", não "0 dias".
 */
export function formatDuration(days: number | null | undefined): string {
  if (days === null || days === undefined || !Number.isFinite(days)) return '—'
  const total = Math.round(Math.abs(days) * 1440)
  if (total === 0) return days === 0 ? '0 min' : 'menos de 1 min'
  const d = Math.floor(total / 1440)
  const h = Math.floor((total % 1440) / 60)
  const m = total % 60
  const parts: string[] = []
  if (d > 0) parts.push(`${String(d)} ${d === 1 ? 'dia' : 'dias'}`)
  if (h > 0) parts.push(`${String(h)} h`)
  if (m > 0) parts.push(`${String(m)} min`)
  return LIST.format(parts)
}
