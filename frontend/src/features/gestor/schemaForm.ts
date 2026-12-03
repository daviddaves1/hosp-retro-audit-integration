/**
 * Formulário de parâmetros gerado pelo JSON Schema de GET /rules/kinds. Não há código por tipo
 * de regra: um tipo novo no backend (rules_engine/kinds.py) aparece aqui sem mudar o frontend.
 * Os rótulos em português são só para chaves conhecidas; as demais usam a descrição do schema.
 */
import { ITEM_CATEGORY } from '@/domain/labels'

import type { JsonSchema } from './types'

export type ParamKind =
  'integer' | 'decimal' | 'boolean' | 'enum' | 'string' | 'string-list' | 'enum-list' | 'json'

export interface ParamField {
  name: string
  label: string
  help?: string
  kind: ParamKind
  required: boolean
  options?: { value: string; label: string }[]
  min?: number
  max?: number
  exclusiveMin?: number
  minItems?: number
  default?: unknown
}

export type ParamValue = string | boolean | string[]
export type ParamValues = Record<string, ParamValue>

const PARAM_LABELS: Record<string, string> = {
  tolerance: 'Tolerância (R$)',
  grace_days: 'Dias de tolerância',
  categories: 'Categorias de item',
  same_sector: 'Só no mesmo setor',
  codes: 'Códigos',
  tolerance_days: 'Dias de tolerância',
  max_per_day: 'Máximo por dia',
  min_unit_price: 'Valor unitário mínimo (R$)',
  item_code: 'Código do item',
  max_quantity: 'Quantidade máxima',
  period: 'Período',
  item_codes: 'Códigos dos itens',
  allowed_procedures: 'Procedimentos principais permitidos',
}

const OPTION_LABELS: Record<string, string> = {
  ...ITEM_CATEGORY,
  ACCOUNT: 'Por conta',
  DAY: 'Por dia',
}

function resolve(schema: JsonSchema, root: JsonSchema): JsonSchema {
  if (schema.$ref) {
    const name = schema.$ref.split('/').pop() ?? ''
    return root.$defs?.[name] ?? {}
  }
  return schema
}

function options(values: string[]): { value: string; label: string }[] {
  return values.map((value) => ({ value, label: OPTION_LABELS[value] ?? value }))
}

function fieldFor(name: string, raw: JsonSchema, root: JsonSchema, required: boolean): ParamField {
  let schema = resolve(raw, root)
  const variants = (schema.anyOf ?? []).map((s) => resolve(s, root))
  const nonNull = variants.filter((s) => s.type !== 'null')
  const base: ParamField = {
    name,
    label: PARAM_LABELS[name] ?? raw.description ?? raw.title ?? name,
    help: PARAM_LABELS[name] ? raw.description : undefined,
    kind: 'json',
    required,
    default: raw.default,
  }
  // Decimal do Pydantic: anyOf [number, string]
  if (nonNull.length === 2 && nonNull.some((s) => s.type === 'number')) {
    const number = nonNull.find((s) => s.type === 'number') ?? {}
    return { ...base, kind: 'decimal', min: number.minimum, exclusiveMin: number.exclusiveMinimum }
  }
  if (nonNull.length === 1 && nonNull[0]) schema = nonNull[0]
  if (schema.enum) return { ...base, kind: 'enum', options: options(schema.enum) }
  switch (schema.type) {
    case 'integer':
      return { ...base, kind: 'integer', min: schema.minimum, max: schema.maximum }
    case 'number':
      return {
        ...base,
        kind: 'decimal',
        min: schema.minimum,
        exclusiveMin: schema.exclusiveMinimum,
      }
    case 'boolean':
      return { ...base, kind: 'boolean' }
    case 'string':
      return { ...base, kind: 'string' }
    case 'array': {
      const items = schema.items ? resolve(schema.items, root) : {}
      if (items.enum) {
        return {
          ...base,
          kind: 'enum-list',
          options: options(items.enum),
          minItems: schema.minItems,
        }
      }
      if (items.type === 'string')
        return { ...base, kind: 'string-list', minItems: schema.minItems }
      return base
    }
    default:
      return base
  }
}

export function paramFields(schema: JsonSchema): ParamField[] {
  const required = new Set(schema.required ?? [])
  return Object.entries(schema.properties ?? {}).map(([name, s]) =>
    fieldFor(name, s, schema, required.has(name)),
  )
}

/** Valores iniciais: os parâmetros da versão atual (nova versão) ou os padrões do schema. */
export function initialValues(fields: ParamField[], params?: Record<string, unknown>): ParamValues {
  const values: ParamValues = {}
  for (const f of fields) {
    const current = params && f.name in params ? params[f.name] : f.default
    switch (f.kind) {
      case 'boolean':
        values[f.name] = current === true
        break
      case 'enum-list':
        values[f.name] = Array.isArray(current) ? current.map(String) : []
        break
      case 'string-list':
        values[f.name] = Array.isArray(current) ? current.map(String).join(', ') : ''
        break
      case 'json':
        values[f.name] = current === undefined || current === null ? '' : JSON.stringify(current)
        break
      default:
        values[f.name] =
          typeof current === 'string' || typeof current === 'number' ? String(current) : ''
    }
  }
  return values
}

function splitList(text: string): string[] {
  return text
    .split(/[,;\n]/)
    .map((s) => s.trim())
    .filter(Boolean)
}

/**
 * Converte o formulário nos parâmetros da API. Campo opcional vazio fica de fora, para o
 * backend aplicar o padrão. A validação final é sempre a da API (Pydantic).
 */
/**
 * Número digitado em pt-BR ("1.500,50", "5.000") ou no formato da API ("150.00"), como texto
 * com ponto decimal. Ponto seguido de grupos de 3 dígitos, sem vírgula, é milhar: "5.000" é cinco
 * mil, não 5. O valor vindo da API tem 2 casas e nunca cai nesse caso.
 */
export function normalizeDecimal(text: string): string {
  if (text.includes(',')) return text.replace(/\./g, '').replace(',', '.')
  if (/^\d{1,3}(\.\d{3})+$/.test(text)) return text.replace(/\./g, '')
  return text
}

export function buildParams(
  fields: ParamField[],
  values: ParamValues,
): { params: Record<string, unknown>; errors: Record<string, string> } {
  const params: Record<string, unknown> = {}
  const errors: Record<string, string> = {}
  for (const f of fields) {
    const value = values[f.name]
    const text = typeof value === 'string' ? value.trim() : ''
    switch (f.kind) {
      case 'boolean':
        params[f.name] = value === true
        break
      case 'enum-list':
      case 'string-list': {
        const list = Array.isArray(value) ? value : splitList(text)
        if (list.length === 0) {
          if (f.required || (f.minItems ?? 0) > 0) errors[f.name] = 'Informe pelo menos um valor.'
          break
        }
        params[f.name] = list
        break
      }
      case 'integer': {
        if (text === '') {
          if (f.required) errors[f.name] = 'Campo obrigatório.'
          break
        }
        const n = Number(text)
        if (!Number.isInteger(n)) errors[f.name] = 'Informe um número inteiro.'
        else if (f.min !== undefined && n < f.min) errors[f.name] = `Mínimo: ${f.min}.`
        else if (f.max !== undefined && n > f.max) errors[f.name] = `Máximo: ${f.max}.`
        else params[f.name] = n
        break
      }
      case 'decimal': {
        if (text === '') {
          if (f.required) errors[f.name] = 'Campo obrigatório.'
          break
        }
        const normalized = normalizeDecimal(text)
        const n = Number(normalized)
        if (!/^\d+(\.\d+)?$/.test(normalized) || !Number.isFinite(n)) {
          errors[f.name] = 'Informe um número (ex.: 150,00).'
        } else if (f.exclusiveMin !== undefined && n <= f.exclusiveMin) {
          errors[f.name] = `Precisa ser maior que ${f.exclusiveMin}.`
        } else if (f.min !== undefined && n < f.min) {
          errors[f.name] = `Mínimo: ${f.min}.`
        } else {
          params[f.name] = normalized
        }
        break
      }
      case 'enum':
      case 'string':
        if (text === '') {
          if (f.required) errors[f.name] = 'Campo obrigatório.'
          break
        }
        params[f.name] = text
        break
      case 'json':
        if (text === '') {
          if (f.required) errors[f.name] = 'Campo obrigatório.'
          break
        }
        try {
          params[f.name] = JSON.parse(text) as unknown
        } catch {
          errors[f.name] = 'JSON inválido.'
        }
        break
    }
  }
  return { params, errors }
}
