import type { Rule, RuleKindInfo } from '@/features/gestor/types'

/** Catálogo de tipos como o de GET /rules/kinds (recorte de rules_engine/kinds.py). */
export const KINDS: RuleKindInfo[] = [
  {
    kind: 'HIGH_COST_ITEM',
    title: 'Item de alto custo exige justificativa',
    description: 'Aponta itens com valor unitário acima do limite.',
    params_schema: {
      $defs: {
        ItemCategory: { enum: ['OPME', 'MATERIAL', 'MEDICAMENTO'], type: 'string' },
      },
      properties: {
        min_unit_price: {
          anyOf: [{ exclusiveMinimum: 0, type: 'number' }, { type: 'string' }],
          title: 'Min Unit Price',
        },
        categories: { items: { $ref: '#/$defs/ItemCategory' }, title: 'Categories', type: 'array' },
      },
      required: ['min_unit_price'],
      type: 'object',
    },
  },
  {
    kind: 'GUIDE_EXPIRED',
    title: 'Atendimento após a validade da guia',
    description: 'Compara a data do atendimento com a validade da guia.',
    params_schema: { properties: {}, type: 'object' },
  },
]

export function rule(overrides: Partial<Rule> = {}): Rule {
  return {
    id: 'r-1',
    code: 'ALTO_CUSTO_JUSTIFICATIVA',
    version: 1,
    name: 'Alto custo exige justificativa',
    description: null,
    kind: 'HIGH_COST_ITEM',
    params: { min_unit_price: '150.00', categories: ['OPME', 'MATERIAL'] },
    severity: 'NON_FATAL',
    glosa_type: 'ASSISTENCIAL',
    scope: 'OPERATOR',
    contract_id: null,
    valid_from: '2026-01-01',
    valid_to: null,
    active: true,
    created_by: 'gestor1',
    created_at: '2026-01-01T12:00:00Z',
    ...overrides,
  }
}
