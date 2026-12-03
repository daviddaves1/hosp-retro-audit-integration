import type { ConsolidatedResult } from '@/api/types'
import { safeFilename, saveBlob } from '@/lib/download'

/**
 * Exportação do resultado consolidado (RF17) para o hospital gerar o XML TISS já ajustado.
 * Os valores saem como a API manda (texto com ponto decimal), sem passar por número de ponto
 * flutuante, para não perder centavos.
 */
const CSV_COLUMNS = [
  'item_id',
  'seq',
  'codigo',
  'categoria',
  'valor_cobrado',
  'valor_glosado',
  'valor_aprovado',
  'entra_no_total',
] as const

/** Campo CSV (RFC 4180): entre aspas quando tem vírgula, aspas ou quebra de linha. */
export function csvField(value: string | number | boolean): string {
  const text = String(value)
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text
}

/** Texto livre (código do item): começando com = + - @ ganha apóstrofo (injeção de fórmula). */
export function csvText(value: string): string {
  return csvField(/^[=+\-@\t\r]/.test(value) ? `'${value}` : value)
}

export function resultToCsv(result: ConsolidatedResult): string {
  const rows = result.lines.map((line) =>
    [
      csvField(line.item_id),
      csvField(line.seq),
      csvText(line.code),
      csvField(line.category),
      csvField(line.billed),
      csvField(line.glosa),
      csvField(line.approved),
      csvField(line.counts_in_total),
    ].join(','),
  )
  return [CSV_COLUMNS.join(','), ...rows].join('\r\n') + '\r\n'
}

export function resultToJson(result: ConsolidatedResult): string {
  return JSON.stringify(result, null, 2)
}

export function saveResult(result: ConsolidatedResult, format: 'json' | 'csv'): void {
  const name = `resultado-${safeFilename(result.external_id)}.${format}`
  const blob =
    format === 'csv'
      ? new Blob([resultToCsv(result)], { type: 'text/csv;charset=utf-8' })
      : new Blob([resultToJson(result)], { type: 'application/json' })
  saveBlob(blob, name)
}
