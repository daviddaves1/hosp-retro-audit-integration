/**
 * Leitura da evidência das ocorrências (RNF11). A evidência é um JSON livre, que cada regra ou
 * detector monta; aqui não há código por regra: só rótulos para chaves conhecidas e a formatação
 * em reais dos campos de valor. Chave nova aparece com o nome técnico, nunca some.
 */
export const EVIDENCE_LABELS: Record<string, string> = {
  // comuns
  seq: 'Seq.',
  code: 'Código',
  description: 'Descrição',
  name: 'Nome',
  date: 'Data',
  performed_on: 'Data',
  sector: 'Setor',
  quantity: 'Quantidade',
  total: 'Total',
  unit_price: 'Valor unitário',
  items: 'Itens',
  item: 'Item',
  source: 'Fonte',
  check: 'Verificação',
  thresholds: 'Limites usados',
  history: 'Histórico',
  samples: 'Contas no histórico',
  min_samples: 'Amostra mínima',
  guide_number: 'Guia',
  // quantidade atípica
  median: 'Mediana',
  p95: 'Percentil 95',
  factor: 'Fator',
  account_quantity: 'Quantidade na conta',
  // fase da cirurgia
  clinical_phase: 'Fase da cirurgia',
  expected_phases: 'Fases esperadas',
  account_total: 'Custo na conta',
  mad: 'Desvio absoluto mediano',
  threshold: 'Limite',
  top_items: 'Maiores itens',
  mad_k: 'k (MAD)',
  min_factor: 'Fator mínimo',
  rare_share: 'Fatia rara',
  accounts_with_item: 'Contas com o item',
  accounts_in_phase: 'Contas com o item nessa fase',
  per_phase: 'Contas por fase',
  share: 'Fatia',
  // redundância e custo
  active_ingredient: 'Princípio ativo',
  therapeutic_class: 'Classe terapêutica',
  kept_active_ingredient: 'Princípio ativo mantido',
  redundant_active_ingredient: 'Princípio ativo redundante',
  equivalence_group: 'Grupo de equivalência',
  alternative: 'Alternativa',
  reference_price: 'Preço de referência',
  price_ratio: 'Razão de preço',
  potential_saving: 'Diferença potencial',
  ratio: 'Razão mínima',
  min_saving: 'Economia mínima',
  accounts: 'Contas',
  with_alternative: 'Contas com a alternativa',
  sufficient: 'Histórico suficiente',
}

/** Campos de valor em reais quando vêm como texto decimal (a quantidade vem como número). */
export const MONEY_KEYS = new Set([
  'total',
  'unit_price',
  'reference_price',
  'potential_saving',
  'account_total',
  'median',
  'mad',
  'threshold',
  'min_saving',
  'amount',
])

const PHASES: Record<string, string> = {
  PRE_OP: 'Pré-operatória',
  INTRA_OP: 'Intraoperatória',
  POST_OP: 'Pós-operatória',
}

const CHECKS: Record<string, string> = {
  EXPECTED_PHASE: 'Fora da fase esperada (catálogo)',
  RARE_IN_PHASE: 'Raro nessa fase (histórico)',
  PHASE_COST: 'Custo da fase acima do usual',
}

export function evidenceLabel(key: string): string {
  return EVIDENCE_LABELS[key] ?? PHASES[key] ?? key.replace(/_/g, ' ')
}

/** Tradução de valores de texto conhecidos (fases e tipo de verificação). */
export function evidenceText(value: string): string {
  return PHASES[value] ?? CHECKS[value] ?? value
}

export function isMoneyField(key: string, value: unknown): value is string {
  return MONEY_KEYS.has(key) && typeof value === 'string' && /^-?\d+(\.\d+)?$/.test(value)
}
