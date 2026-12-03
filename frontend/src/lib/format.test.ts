import { daysUntil, formatDate, formatDateTime, formatDuration, formatMoney } from './format'
import { formatBytes, moneyToInput, parseMoneyInput } from './money'

const nbsp = (s: string) => s.replace(/\u00a0/g, ' ')

describe('formatação', () => {
  it('duração exata em dias, horas e minutos (sem "23,06 dias")', () => {
    expect(formatDuration(23 + 1 / 24 + 26 / 1440)).toBe('23 dias, 1 h e 26 min')
    expect(formatDuration(23.06)).toBe('23 dias, 1 h e 26 min')
    expect(formatDuration(1)).toBe('1 dia')
    expect(formatDuration(30.5)).toBe('30 dias e 12 h')
    expect(formatDuration(0.25)).toBe('6 h')
    expect(formatDuration(3 / 1440)).toBe('3 min')
    expect(formatDuration(0.000002)).toBe('menos de 1 min')
    expect(formatDuration(0)).toBe('0 min')
    expect(formatDuration(null)).toBe('—')
  })

  it('valor da API em reais', () => {
    expect(nbsp(formatMoney('4350.00'))).toBe('R$ 4.350,00')
    expect(formatMoney(null)).toBe('—')
    expect(formatMoney('abc')).toBe('abc')
  })

  it('data sem hora não muda de dia por causa do fuso', () => {
    expect(formatDate('2026-11-03')).toBe('03/11/2026')
    expect(formatDate(null)).toBe('—')
  })

  it('data e hora no fuso de Brasília', () => {
    expect(formatDateTime('2026-11-03T13:30:00Z')).toBe('03/11/2026, 10:30')
    expect(formatDateTime('x')).toBe('x')
  })

  it('dias até o prazo', () => {
    const today = new Date(2026, 11, 3)
    expect(daysUntil('2026-12-03', today)).toBe(0)
    expect(daysUntil('2026-12-06', today)).toBe(3)
    expect(daysUntil('2026-12-01', today)).toBe(-2)
  })
})

describe('valor digitado', () => {
  it.each([
    ['4.350,00', '4350.00'],
    ['4350,5', '4350.50'],
    ['4350.00', '4350.00'],
    ['R$ 650', '650.00'],
  ])('%s vira %s', (raw, expected) => {
    expect(parseMoneyInput(raw)).toBe(expected)
  })

  it.each(['', '0', '-10', '12,345', 'abc', '1.2.3'])('"%s" é inválido', (raw) => {
    expect(parseMoneyInput(raw)).toBeNull()
  })

  it('volta para o campo e tamanho de arquivo', () => {
    expect(moneyToInput('4350.00')).toBe('4350,00')
    expect(formatBytes(512)).toBe('512 B')
    expect(formatBytes(2048)).toBe('2,0 KB')
    expect(formatBytes(3 * 1024 * 1024)).toBe('3,0 MB')
  })
})
