# ADR-004 — Regras como dados versionados sobre tipos de regra fixos

- **Status:** aceita
- **Data:** 2026-11-27

## Contexto

Hoje as regras ficam "na cabeça do auditor", e regras locais e nacionais às vezes divergem. O
gestor precisa cadastrar e ajustar regras sem deploy (RF10), com histórico (RF11), e a carteirinha
do beneficiário define qual regra vale (RN04).

## Decisão

- **Tipos de regra** são algoritmos em código, testados um a um (`rules_engine/kinds.py`):
  `ITEM_VALUE_MISMATCH`, `ITEM_OUTSIDE_STAY`, `DUPLICATE_ITEM`, `DAILY_RATE_VS_STAY`,
  `MULTIPLE_ROOM_FEES`, `HIGH_COST_ITEM`, `MAX_QUANTITY`, `ITEM_NOT_AUTHORIZED`, `GUIDE_EXPIRED`,
  `ITEM_REQUIRES_PROCEDURE`.
- **Regras** são linhas no banco: tipo + parâmetros validados + severidade (fatal/não fatal) + tipo
  de glosa (administrativa/assistencial) + escopo (nacional, operadora ou contrato) + vigência.
- **Trava de governança:** regra `ASSISTENCIAL` nunca é `FATAL`. Glosa automática (`AUTO_FATAL`)
  fica só para erro administrativo objetivo; julgamento clínico passa sempre pelo auditor. A API
  (criação e nova versão) e a carga do catálogo recusam a combinação
  (`rules_engine/governance.py`).
- Editar = publicar nova versão; a anterior é desativada e preservada. Cada ocorrência guarda o
  código e a versão da regra que disparou.
- Precedência (RN04): regra do contrato > (operadora × nacional, conforme `precedence` do contrato).
  Sem contrato identificado, vale a da operadora.
- Não há execução de código vindo do banco (nada de `eval` ou SQL livre): parâmetros desconhecidos
  são recusados.

## Consequências

- Um novo tipo de verificação exige código + teste; uma nova regra de um tipo existente, só cadastro.
- O catálogo inicial (`infra/seed/catalogo-inicial.json`) veio das verificações observadas na conta
  real analisada. **Precisa ser validado com a auditoria da operadora** antes de uso real.
