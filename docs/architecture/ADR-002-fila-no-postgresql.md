# ADR-002 — Fila de trabalhos no próprio PostgreSQL (outbox transacional)

- **Status:** aceita
- **Data:** 2026-11-27

## Contexto

O RF22/RNF10 pede que nenhuma conta se perca quando um sistema cai e que tudo seja reprocessado na
volta. A proposta anterior citava RabbitMQ. Um broker separado resolve a entrega, mas cria um
problema clássico: gravar a conta no banco e publicar a mensagem no broker são duas operações; se a
segunda falhar, a conta fica aceita e nunca é auditada.

## Decisão

Usar uma tabela `jobs` no PostgreSQL como fila:

- o job é gravado **na mesma transação** que a conta (padrão *transactional outbox*): ou os dois
  existem, ou nenhum;
- workers reservam trabalhos com `SELECT … FOR UPDATE SKIP LOCKED` (vários workers sem disputa);
- falha → nova tentativa com backoff exponencial (15 s, 30 s, 60 s… até 1 h);
- esgotadas as tentativas → `DEAD`, visível em `GET /api/v1/admin/jobs/dead` e reenfileirável;
- trava com expiração: se o worker morrer no meio, outro retoma.

Tipos de trabalho: pré-auditoria, entrega de webhook ao hospital e varredura de prazos.

## Consequências

- Uma peça de infraestrutura a menos para operar e proteger.
- Vazão adequada ao volume de contas de uma operadora regional (milhares por dia). Se um dia
  for necessário, a interface `queue/jobs.py` permite trocar por um broker mantendo o outbox.
