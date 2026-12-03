# Roadmap e Planejamento de Sprints — HospAudit

**Organização:** `hosp-audit-org` (`hosp-audit-org/hosp-retro-audit-integration`)  
**Objetivo:** Concluir os ajustes de integração do backend, evoluir a IA da pré-auditoria (genérica, com o cenário cardiovascular como exemplo nos dados) e entregar o Frontend web integrado ponta a ponta.

> **Boa prática:** cada item `[ ]` abaixo foi estruturado para virar uma **GitHub Issue** e ser acompanhado no **GitHub Projects (Kanban)** da organização `hosp-audit-org`, com Pull Requests direcionados para `develop` (e releases para `main`).

---

## Pré-requisito — Setup da Organização `hosp-audit-org`

- [ ] **Atualizar remote local (ambos os devs):**
  - HTTPS: `git remote set-url origin https://github.com/hosp-audit-org/hosp-retro-audit-integration.git`
  - SSH: `git remote set-url origin git@github.com:hosp-audit-org/hosp-retro-audit-integration.git`
- [ ] **Restaurar edições temporárias locais** (`git restore infra/docker-compose.yml`) antes de abrir PRs.
- [ ] **Configurar GitHub da organização:** permissões de Actions/GHCR (`ghcr.io/hosp-audit-org/hosp-retro-audit-integration`) e proteção de branch em `main` e `develop`.

---

## Sprint 1 — Destravamento de Integração + Fundação do Frontend & IA Base
**Meta da Sprint:** Destravar autenticação web (Keycloak PKCE + faturista), garantir a trava assistencial no backend e colocar o esqueleto do Frontend rodando com login real e tela do Auditor.

### Frente Backend (`feat/backend-integracao-ui`)
- [ ] **S1-BE-01 | Client OIDC `hospaudit-web` no Keycloak:** configurar Authorization Code + PKCE S256 em `infra/keycloak/realm-hospaudit.json` com mapper de audiência `hospaudit-api` e `redirectUris`/`webOrigins` para dev (`5173`) e gateway (`8443`). *(Ver [ADR-007](architecture/ADR-007-frontend-auth-e-governanca-assistencial.md)).*
- [ ] **S1-BE-02 | Acesso web do Faturista sem quebrar mTLS de máquina:** criar usuário humano de faturista (`faturista1`, `hospital_code: HOSP-A`), ajustar `infra/nginx/nginx.conf` (mTLS obrigatório apenas para `/accounts`, `/adapters` e `/operadora`) e `src/hospaudit/security/auth.py` (`_check_client_cert_binding`).
- [ ] **S1-BE-03 | Endpoints e campos de apoio à UI:**
  - `GET /api/v1/admin/hospitals` em `src/hospaudit/admin/api.py`;
  - listagem de contratos para o seletor de regras de escopo `CONTRACT`;
  - incluir `item_code` e `item_description` (ou resumo dos itens) na resposta de `ProviderAccountView` (`src/hospaudit/audit/provider_api.py`).
- [ ] **S1-BE-04 | Trava de governança assistencial:** em `RuleBody._check` (`src/hospaudit/rules_engine/api.py`), proibir `glosa_type == ASSISTENCIAL` com `severity == FATAL` + teste unitário/integração.
- [ ] **S1-BE-05 | Re-exportar `docs/architecture/openapi.json`** após os novos endpoints.

### Frente Frontend (`feat/frontend-web`)
- [x] **S1-FE-01 | Setup do projeto `frontend/`:** React + TypeScript + Vite + Tailwind CSS + `shadcn/ui` + TanStack Query + React Router + `oidc-client-ts`.
- [x] **S1-FE-02 | Contrato tipado automático:** gerar `src/api/schema.d.ts` via `openapi-typescript` a partir de `docs/architecture/openapi.json` e criar cliente HTTP único (Bearer token + refresh + tratamento de `application/problem+json`).
- [x] **S1-FE-03 | Autenticação PKCE e Shell por Perfil:** login via Keycloak (`hospaudit-web`), extração de roles (`AUDITOR`, `GESTOR`, `HOSPITAL`), `ProtectedRoute` e layout base (Sidebar + Topbar).
- [x] **S1-FE-04 | Telas do Auditor (v1):**
  - Fila priorizada (`GET /api/v1/audit/queue`, `mine=true`, alertas de prazo `/alerts`, botão `claim`);
  - Mesa da conta (`GET /api/v1/audit/accounts/{id}`): visualização de itens, ocorrências (Regras Fatais, Não Fatais e IA), decisão `CONFIRM`/`DISMISS` (justificativa ≥ 10 caracteres), glosa manual, download autenticado de anexos e `complete-review`.

**Critério de Aceitação (DoD) da Sprint 1:**
- `uv run pytest --cov` (≥ 85%), `ruff` e `mypy` verdes no backend;
- Usuário `auditor1` faz login no Frontend via Keycloak, assume uma conta da fila, decide ocorrências e conclui a revisão.

---

## Sprint 2 — IA da Pré-Auditoria (3 Frentes, exemplo cardiovascular) + Telas de Gestor e Prestador
**Meta da Sprint:** Implementar os 3 detectores de IA pedidos, de forma genérica e com o cenário cardiovascular como exemplo nos dados, e concluir todas as telas de Gestor e Portal do Prestador.

### Frente Backend / IA (`feat/backend-ia-cardiovascular`)
*(Especificação detalhada em [proposta-ia-auditoria-cardiovascular.md](requirements/proposta-ia-auditoria-cardiovascular.md); o que foi implementado está na seção 6 dela.)*

> O código não tem nada específico de cardiologia: o exemplo cardiovascular está só nos dados (catálogo e contas sintéticas). Os nomes `Cardiovascular...` e `AI_CARDIO_...` foram trocados pelos genéricos abaixo.

- [x] **S2-IA-01 | Modelo de fase cirúrgica e catálogo farmacológico:** migração Alembic `0004` (`performed_at`, `clinical_phase` em `account_items`), `infer_clinical_phase` (`PRE_OP`, `INTRA_OP`, `POST_OP`) e seed `infra/seed/catalogo-farmacologico.json`.
- [x] **S2-IA-02 | `TherapeuticRedundancyDetector` (`AI_THERAPEUTIC_REDUNDANCY`):** alertar múltiplos medicamentos da mesma classe terapêutica quando bastava 1.
- [x] **S2-IA-03 | `CostEffectivenessDetector` (`AI_COST_ALTERNATIVE`):** alertar medicamento de alto custo (ex.: R\$ 5.000,00) quando houver equivalente padrão (ex.: R\$ 650,00), com cálculo da diferença potencial.
- [x] **S2-IA-04 | `PhaseOutlierDetector` (`AI_PHASE_OUTLIER`):** detecção local de outliers/discrepâncias por fase cirúrgica (pré/intra/pós-op) e itens fora de fase (100% local, LGPD + RNF11).
- [x] **S2-IA-05 | `CompositeAnomalyDetector` + Fixtures cardiovasculares (exemplo):** plugar em `run_pre_audit`, criar contas sintéticas cardiovasculares em `tests/fixtures/contas_cardio.py` e cobrir com testes unitários e de integração.

### Frente Frontend (`feat/frontend-web`)
- [x] **S2-FE-01 | Contestações no Auditor + Destaques de IA:** exibir alertas da IA com evidência numérica/fase cirúrgica e fluxo de resposta a contestações (`MAINTAIN`/`REVERSE`).
- [x] **S2-FE-02 | Telas do Gestor:**
  - Dashboard de indicadores (`/analytics/summary`, `/comparison`, cadastro de `baselines`);
  - Gestão de regras (`/rules`, formulário dinâmico via `/rules/kinds`, nova versão `/versions`, `deactivate`, bloqueando `ASSISTENCIAL + FATAL` na UI);
  - Prestadores (`/admin/hospitals` com modal de visualização única do `webhook_secret`);
  - Trilha de auditoria (`/admin/audit-log` + selo `/audit-log/verify`) e fila morta (`/admin/jobs/dead` + `retry`).
- [x] **S2-FE-03 | Portal do Prestador / Faturista:**
  - Lista de contas (`/provider/accounts`) e notificações (`/provider/notifications` + `ack`);
  - Detalhe da conta, upload de documento de suporte, botão **Aceitar** (`/glosas/{id}/accept`) e modal **Contestar** (`multipart/form-data`, até 5 arquivos);
    - *Entregue:* os documentos de suporte entram como anexos da contestação. O upload avulso (`POST /accounts/{id}/documents`) é rota de máquina com mTLS e não é aberto ao navegador; levá-lo ao portal exigiria uma rota nova em `/provider` (mudança de segurança, ADR-003). Decisão de 03/12/2026: os anexos da contestação bastam por ora.
  - Resultado consolidado (`/provider/accounts/{id}/result`) com exportação JSON/CSV para geração do XML TISS.

**Critério de Aceitação (DoD) da Sprint 2:**
- Contas sintéticas do exemplo cardiovascular disparam os 3 novos alertas explicáveis da IA sem quebrar testes existentes;
- Fluxo completo Auditor ↔ Faturista ↔ Gestor operando 100% pela interface web.

---

## Sprint 3 — Integração Docker/Nginx, CI Unificado e Demonstração E2E
**Meta da Sprint:** Subir tudo com um único `docker compose up --build` atrás do gateway `nginx`, integrar o build do frontend no CI e validar o roteiro de apresentação.

- [x] **S3-INT-01 | Containerização do Frontend:** ~~criar `frontend/Dockerfile` multi-stage (Node 22 → nginx não-root) e adicionar serviço `frontend` em `infra/docker-compose.yml`.~~ Decisão de 03/12/2026: sem imagem nova; o build (`frontend/dist`) vai no pacote do deploy (`web/`) e é servido pelo próprio gateway, montado só leitura.
- [x] **S3-INT-02 | Gateway unificado (`infra/nginx/nginx.conf`):** servir o SPA em `/` na porta `8443` (mesma origem da API, eliminando problemas de CORS em staging/produção). Feito nos gateways de dev e de produção, com CSP restritiva e `try_files` para o `index.html`.
- [x] **S3-INT-03 | CI do Frontend (`.github/workflows/ci.yml`):** adicionar job `frontend` (`npm ci`, lint, `tsc --noEmit`, `npm run build`).
- [x] **S3-INT-04 | Script simulador de integração (`infra/scripts/demo_cardio.sh`):** simula Tasy e SGU via mTLS (envia guia + conta cardiovascular sintética → humanos auditam e contestam na web → SGU envia XML divergente e depois corrigido → registra pagamento). Carrega antes 5 contas finalizadas por procedimento (histórico da IA) e roda contra a produção com `DEMO_HOST`, `DEMO_CERTS_DIR` e `DEMO_SECRETS_FILE`.
- [ ] **S3-INT-05 | Teste ponta a ponta e merge:** validar fluxo completo do zero (`docker compose up --build`), revisar PRs em `develop` e promover release para `main`.

**Critério de Aceitação (DoD) da Sprint 3:**
- `docker compose up --build` sobe todo o ecossistema (API + Worker + Frontend + Gateway + Keycloak + PostgreSQL);
- Pipeline `ci.yml` 100% verde no GitHub da organização `hosp-audit-org`;
- Roteiro de demonstração executado de ponta a ponta sem ajustes manuais.
