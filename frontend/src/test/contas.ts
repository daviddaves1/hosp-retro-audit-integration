import type { AccountDetail, Finding, Glosa, QueueEntry } from '@/api/types'

/** Conta fictícia (dados sintéticos, como os de tests/fixtures do backend). */
export const ACCOUNT_ID = '11111111-1111-4111-8111-111111111111'

export function finding(overrides: Partial<Finding> = {}): Finding {
  return {
    id: 'f-1',
    item_id: 'i-1',
    rule_code: 'AI_COST_ALTERNATIVE',
    rule_version: 1,
    source: 'AI',
    severity: 'NON_FATAL',
    glosa_type: 'ADMINISTRATIVA',
    message: 'Stent farmacológico com equivalente mais barato no histórico.',
    evidence: { reference_price: '650.00', price_ratio: 7.69, potential_saving: '4350.00' },
    suggested_amount: '4350.00',
    status: 'OPEN',
    decided_by: null,
    decided_at: null,
    decision_note: null,
    ...overrides,
  }
}

export function account(overrides: Partial<AccountDetail> = {}): AccountDetail {
  return {
    id: ACCOUNT_ID,
    hospital_code: 'HOSP-A',
    external_id: 'CT-CARDIO-0001',
    guide_number: 'G-CARDIO-0001',
    beneficiary_card_last4: '0001',
    contract_code: 'CTR-01',
    authorization_linked: true,
    admission_at: '2026-11-02T08:00:00-03:00',
    discharge_at: '2026-11-05T10:00:00-03:00',
    closed_at: '2026-11-06T09:00:00-03:00',
    care_type: 'INTERNACAO',
    accommodation: 'APARTAMENTO',
    main_procedure_code: '97000101',
    cid_code: 'I25.1',
    total_billed: '18500.00',
    fees_outside_total: '0.00',
    status: 'PENDING_REVIEW',
    assigned_auditor: 'auditor1',
    payment_deadline: '2026-12-20',
    items: [
      {
        id: 'i-1',
        seq: 1,
        category: 'OPME',
        code: '70000001',
        description: 'Stent farmacológico',
        performed_on: '2026-11-03',
        sector: 'Hemodinâmica',
        quantity: '1',
        unit: 'UN',
        unit_price: '5000.00',
        total: '5000.00',
        professional_role: null,
        access_route: null,
        counts_in_total: true,
        performed_at: null,
        clinical_phase: 'INTRA_OP',
      },
    ],
    findings: [
      finding(),
      finding({
        id: 'f-2',
        rule_code: 'GUIA_VENCIDA',
        source: 'RULE',
        severity: 'FATAL',
        message: 'Guia vencida na data do atendimento.',
        evidence: {},
        status: 'CONFIRMED',
        decided_by: 'sistema',
      }),
    ],
    glosas: [],
    documents: [],
    ...overrides,
  }
}

export function queueEntry(overrides: Partial<QueueEntry> = {}): QueueEntry {
  return {
    account_id: ACCOUNT_ID,
    hospital_code: 'HOSP-A',
    external_id: 'CT-CARDIO-0001',
    guide_number: 'G-CARDIO-0001',
    status: 'PENDING_REVIEW',
    total_billed: '18500.00',
    payment_deadline: '2026-12-20',
    open_findings: 1,
    contested_glosas: 0,
    assigned_auditor: null,
    ...overrides,
  }
}

/** Glosa contestada pelo hospital, aguardando a resposta do auditor. */
export function contestedGlosa(overrides: Partial<Glosa> = {}): Glosa {
  return {
    id: 'g-1',
    item_id: 'i-1',
    item_code: '70000001',
    item_description: 'Stent farmacológico',
    origin: 'AUDITOR_CONFIRMED',
    glosa_type: 'ADMINISTRATIVA',
    rule_code: 'AI_COST_ALTERNATIVE',
    amount: '4350.00',
    reason: 'Equivalente mais barato disponível no histórico.',
    status: 'CONTESTED',
    created_by: 'auditor1',
    created_at: '2026-11-20T12:00:00Z',
    contestations: [
      {
        id: 'c-1',
        argument: 'Paciente com indicação de stent farmacológico conforme laudo anexo.',
        created_by: 'faturista1',
        created_at: '2026-11-25T12:00:00Z',
        reply: null,
        decision: null,
        replied_by: null,
        replied_at: null,
      },
    ],
    ...overrides,
  }
}
