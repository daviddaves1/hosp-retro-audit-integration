import { isBlockedCombination, todayIso } from './governance'
import { buildParams, initialValues, normalizeDecimal, paramFields } from './schemaForm'
import type { JsonSchema } from './types'

// Schemas como o Pydantic gera em GET /rules/kinds (rules_engine/kinds.py).
const CATEGORY: JsonSchema = {
  enum: ['HONORARIO', 'OPME', 'MATERIAL'],
  title: 'ItemCategory',
  type: 'string',
}
const HIGH_COST: JsonSchema = {
  $defs: { ItemCategory: CATEGORY },
  properties: {
    min_unit_price: {
      anyOf: [{ exclusiveMinimum: 0, type: 'number' }, { type: 'string' }],
      title: 'Min Unit Price',
    },
    categories: { items: { $ref: '#/$defs/ItemCategory' }, title: 'Categories', type: 'array' },
  },
  required: ['min_unit_price'],
  type: 'object',
}
const OUTSIDE_STAY: JsonSchema = {
  $defs: { ItemCategory: CATEGORY },
  properties: {
    grace_days: { default: 0, maximum: 30, minimum: 0, title: 'Grace Days', type: 'integer' },
    categories: {
      anyOf: [{ items: { $ref: '#/$defs/ItemCategory' }, type: 'array' }, { type: 'null' }],
      default: null,
      title: 'Categories',
    },
    same_sector: { default: true, title: 'Same Sector', type: 'boolean' },
  },
  type: 'object',
}
const MAX_QTY: JsonSchema = {
  properties: {
    item_code: { title: 'Item Code', type: 'string' },
    period: { default: 'ACCOUNT', enum: ['ACCOUNT', 'DAY'], title: 'Period', type: 'string' },
    codes: { items: { type: 'string' }, minItems: 1, title: 'Codes', type: 'array' },
    extra: { type: 'object', title: 'Novo campo' },
  },
  required: ['item_code', 'codes'],
  type: 'object',
}

describe('paramFields', () => {
  it('lê decimal, lista de enum (com $ref), inteiro, booleano, enum e lista de texto', () => {
    expect(paramFields(HIGH_COST)).toMatchObject([
      { name: 'min_unit_price', kind: 'decimal', required: true, exclusiveMin: 0 },
      { name: 'categories', kind: 'enum-list', label: 'Categorias de item' },
    ])
    expect(paramFields(HIGH_COST)[1]?.options).toContainEqual({ value: 'OPME', label: 'OPME' })
    expect(paramFields(OUTSIDE_STAY).map((f) => f.kind)).toEqual([
      'integer',
      'enum-list',
      'boolean',
    ])
    expect(paramFields(MAX_QTY)).toMatchObject([
      { kind: 'string', required: true },
      {
        kind: 'enum',
        options: [
          { value: 'ACCOUNT', label: 'Por conta' },
          { value: 'DAY', label: 'Por dia' },
        ],
      },
      { kind: 'string-list', minItems: 1 },
      { kind: 'json', label: 'Novo campo' },
    ])
  })
})

describe('initialValues e buildParams', () => {
  it('padrões do schema e conversão para a API', () => {
    const fields = paramFields(OUTSIDE_STAY)
    const values = initialValues(fields)
    expect(values).toEqual({ grace_days: '0', categories: [], same_sector: true })
    // lista opcional vazia fica de fora, para o backend usar o padrão
    expect(buildParams(fields, values)).toEqual({
      params: { grace_days: 0, same_sector: true },
      errors: {},
    })
  })

  it('nova versão parte dos parâmetros atuais; decimal aceita vírgula e vai como texto', () => {
    const fields = paramFields(HIGH_COST)
    const values = initialValues(fields, { min_unit_price: '150.00', categories: ['OPME'] })
    expect(values).toEqual({ min_unit_price: '150.00', categories: ['OPME'] })
    expect(buildParams(fields, { ...values, min_unit_price: '1.500,50' }).params).toEqual({
      min_unit_price: '1500.50',
      categories: ['OPME'],
    })
  })

  it('decimal em pt-BR: ponto com grupos de 3 dígitos é milhar', () => {
    expect(normalizeDecimal('5.000')).toBe('5000')
    expect(normalizeDecimal('1.250.000')).toBe('1250000')
    expect(normalizeDecimal('5.000,00')).toBe('5000.00')
    expect(normalizeDecimal('150,5')).toBe('150.5')
    expect(normalizeDecimal('5000.00')).toBe('5000.00')
    expect(normalizeDecimal('2.5')).toBe('2.5')
  })

  it('aponta erros por campo', () => {
    const high = paramFields(HIGH_COST)
    expect(buildParams(high, { min_unit_price: '0', categories: [] }).errors).toEqual({
      min_unit_price: 'Precisa ser maior que 0.',
    })
    expect(
      buildParams(high, { min_unit_price: 'abc', categories: [] }).errors.min_unit_price,
    ).toMatch(/Informe um número/)
    const stay = paramFields(OUTSIDE_STAY)
    expect(
      buildParams(stay, { grace_days: '31', categories: [], same_sector: false }).errors,
    ).toEqual({
      grace_days: 'Máximo: 30.',
    })
    const qty = paramFields(MAX_QTY)
    const result = buildParams(qty, {
      item_code: ' 123 ',
      period: 'DAY',
      codes: 'A1, B2;C3',
      extra: '{x',
    })
    expect(result.params).toEqual({ item_code: '123', period: 'DAY', codes: ['A1', 'B2', 'C3'] })
    expect(result.errors).toEqual({ extra: 'JSON inválido.' })
    expect(buildParams(qty, { item_code: '', period: '', codes: '', extra: '' }).errors).toEqual({
      item_code: 'Campo obrigatório.',
      codes: 'Informe pelo menos um valor.',
    })
  })
})

describe('governança', () => {
  it('só ASSISTENCIAL + FATAL é bloqueada', () => {
    expect(isBlockedCombination('FATAL', 'ASSISTENCIAL')).toBe(true)
    expect(isBlockedCombination('NON_FATAL', 'ASSISTENCIAL')).toBe(false)
    expect(isBlockedCombination('FATAL', 'ADMINISTRATIVA')).toBe(false)
  })

  it('hoje no fuso de Brasília', () => {
    expect(todayIso(new Date('2026-12-04T01:00:00Z'))).toBe('2026-12-03')
  })
})
