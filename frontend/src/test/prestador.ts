import type { ConsolidatedResult, Glosa, ProviderAccount } from '@/api/types'
import type { Principal } from '@/auth/token'

/** Dados fictícios do portal do hospital (nenhum dado real de paciente ou hospital). */
export const faturista: Principal = {
  username: 'faturista1',
  name: 'Faturista Um',
  roles: ['HOSPITAL'],
  hospitalCode: 'HOSP-A',
}

export const PROVIDER_ACCOUNT_ID = '22222222-2222-4222-8222-222222222222'

export function notifiedGlosa(overrides: Partial<Glosa> = {}): Glosa {
  return {
    id: 'g-10',
    item_id: 'i-10',
    item_code: '70000001',
    item_description: 'Stent farmacológico',
    origin: 'AUDITOR_CONFIRMED',
    glosa_type: 'ADMINISTRATIVA',
    rule_code: 'AI_COST_ALTERNATIVE',
    amount: '4350.00',
    reason: 'Equivalente mais barato disponível no histórico.',
    status: 'NOTIFIED',
    created_by: 'auditor1',
    created_at: '2026-11-20T12:00:00Z',
    contestations: [],
    ...overrides,
  }
}

export function providerAccount(overrides: Partial<ProviderAccount> = {}): ProviderAccount {
  return {
    id: PROVIDER_ACCOUNT_ID,
    external_id: 'CONTA-TESTE-001',
    guide_number: 'GUIA-TESTE-001',
    status: 'AWAITING_PROVIDER',
    total_billed: '12500.00',
    rejection_reasons: [],
    glosas: [notifiedGlosa()],
    payment_deadline: '2027-01-15',
    ...overrides,
  }
}

export function consolidated(overrides: Partial<ConsolidatedResult> = {}): ConsolidatedResult {
  return {
    account_id: PROVIDER_ACCOUNT_ID,
    external_id: 'CONTA-TESTE-001',
    guide_number: 'GUIA-TESTE-001',
    status: 'FINALIZED',
    total_billed: '12500.00',
    total_glosa: '4350.00',
    total_approved: '8150.00',
    fees_billed: '0.00',
    fees_glosa: '0.00',
    fees_approved: '0.00',
    account_level_glosa: '0.00',
    lines: [
      {
        item_id: 'i-10',
        seq: 1,
        code: '70000001',
        category: 'OPME',
        billed: '5000.00',
        glosa: '4350.00',
        approved: '650.00',
        counts_in_total: true,
      },
      {
        item_id: 'i-11',
        seq: 2,
        code: '60000002',
        category: 'TAXA',
        billed: '7500.00',
        glosa: '0.00',
        approved: '7500.00',
        counts_in_total: true,
      },
    ],
    glosas: [notifiedGlosa({ status: 'ACCEPTED' })],
    ...overrides,
  }
}
