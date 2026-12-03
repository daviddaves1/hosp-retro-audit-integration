/**
 * Lê um valor em reais digitado pelo usuário e devolve o texto decimal que a API espera
 * ("4350.00"), ou null se for inválido. Aceita "4.350,00", "4350,5", "4350.00" e "4350".
 */
export function parseMoneyInput(raw: string): string | null {
  const text = raw.replace(/\s|R\$/g, '')
  if (text === '') return null
  const normalized = text.includes(',') ? text.replace(/\./g, '').replace(',', '.') : text
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) return null
  const value = Number(normalized)
  if (!Number.isFinite(value) || value <= 0 || value >= 1e12) return null
  return value.toFixed(2)
}

/** Texto decimal da API ("4350.00") para o campo de edição ("4350,00"). */
export function moneyToInput(value: string): string {
  return value.replace('.', ',')
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1).replace('.', ',')} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`
}
