# Integração Hospital × Auditoria Retrospectiva

Sistema para integração entre o sistema hospitalar da rede prestadora (como Tasy ou MV) e a plataforma de auditoria retrospectiva da operadora de saúde, permitindo a pré-auditoria automatizada e assistida de contas hospitalares **antes da geração do XML TISS**, com rastreabilidade, segurança e conformidade com a LGPD.

---

## Pergunta de Pesquisa (PICO) e Objetivos

| Componente | Descrição |
| :--- | :--- |
| **P — População** | Sistemas hospitalares da rede prestadora |
| **I — Intervenção** | Integração entre o sistema da prestadora e o da operadora |
| **C — Comparação** | Processo de auditoria retrospectiva manual feito hoje |
| **O — Desfecho** | Análise de contas parametrizada e menor tempo de faturamento |

- **Objetivo geral:** Analisar se a integração reduz a glosa hospitalar, por meio da parametrização da análise, e diminui o tempo de faturamento em relação à auditoria manual.
- **Objetivos específicos:**
  - Mapear os entraves operacionais e financeiros da auditoria manual;
  - Diferenciar glosas administrativas e assistenciais;
  - Demonstrar a segurança da integração entre sistemas de gestores diferentes;
  - Mensurar o tempo de faturamento (do fechamento da conta até o pagamento).

---

## Fluxo implementado

```text
[Hospital (Tasy 2018/2021 ou formato canônico)]
   │ 1. POST da conta fechada (push, mTLS + OAuth2) — antes do XML TISS
   ▼
[API de recepção] ── valida, pseudonimiza carteirinha/prontuário, grava + enfileira (mesma transação)
   ▼
[Worker de pré-auditoria]
   │ 2. vincula a guia autorizada, identifica o contrato pela carteirinha (RN04)
   │    e aplica as regras vigentes (contrato > local/nacional) + IA explicável
   ├──► regra FATAL ─────────────► glosa automática com justificativa
   └──► NÃO FATAL / sugestão IA ─► fila do auditor (prazo de pagamento primeiro)
   ▼
[Auditor] assume a conta → confirma/descarta → glosa manual → conclui a revisão
   ▼
[Hospital] é notificado (webhook assinado ou consulta) → aceita ou contesta com anexos
   ▼
[Auditor] responde à contestação (mantém/reverte) → conta FINALIZADA → resultado consolidado
   ▼
[Hospital gera o XML TISS ajustado] → [Operadora envia o XML para conferência] → [pagamento]
```

Cada etapa grava um marco de tempo (RF19) e um registro na trilha de auditoria imutável (RNF06).

---

## Stack e arquitetura

**Python 3.13 · FastAPI · SQLAlchemy 2 · Alembic · PostgreSQL 16 · Keycloak (OIDC) · nginx (mTLS) · Docker · GitHub Actions**

O motivo da escolha (e o que muda em relação à proposta com Spring Boot) está em
[ADR-001](docs/architecture/ADR-001-stack-python-fastapi.md). Demais decisões:
[fila no PostgreSQL](docs/architecture/ADR-002-fila-no-postgresql.md) ·
[modelo de segurança](docs/architecture/ADR-003-modelo-de-seguranca.md) ·
[motor de regras](docs/architecture/ADR-004-motor-de-regras.md) ·
[inventário LGPD](docs/compliance/lgpd.md).

Arquitetura hexagonal: o núcleo de auditoria só conhece o modelo canônico; cada sistema hospitalar
entra por um adaptador próprio (`src/hospaudit/adapters/`).

---

## Requisitos atendidos

| Requisito | Onde |
| --- | --- |
| RF01–RF03 recepção, formato TISS, validação e rejeição com motivo | `POST /api/v1/accounts`, `ingestion/` |
| RF04 vínculo com a guia autorizada | `PUT /api/v1/operadora/authorizations`, `audit/pre_audit.py` |
| RF05 contrato pela carteirinha · RN04 precedência local × nacional | `PUT /api/v1/operadora/cards`, `rules_engine/engine.py` |
| RF06–RF08 regras parametrizadas, fatal × não fatal, administrativa × assistencial | `rules_engine/kinds.py` |
| RF09 · RNF11 IA explicável, sempre validada por humano | `rules_engine/anomaly.py` |
| RF10–RF11 cadastro e versionamento de regras | `/api/v1/rules` |
| RF12–RF14 fila priorizada, análise, documentos sem acesso ao prontuário | `/api/v1/audit/*`, `POST /accounts/{id}/documents` |
| RF15–RF17 notificação, contestação, resultado consolidado | `/api/v1/provider/*` |
| RF18 conferência do XML TISS | `POST /api/v1/operadora/xml-conference` |
| RF19–RF21 marcos de tempo, indicadores, linha de base | `/api/v1/analytics/*` |
| RF22 · RNF10 contingência (fila, reprocessamento, alertas de prazo) | `queue/`, `/api/v1/admin/jobs/dead`, `/api/v1/audit/alerts` |
| RNF01–RNF06 segurança e LGPD | `security/`, `infra/`, [ADR-003](docs/architecture/ADR-003-modelo-de-seguranca.md) |
| RNF07–RNF08 TISS como contrato, adaptador por versão | `ingestion/schemas.py`, `adapters/tasy.py` |

A especificação completa dos endpoints fica em `/docs` (Swagger) com a API rodando em
desenvolvimento, e exportada em [`docs/architecture/openapi.json`](docs/architecture/openapi.json).

---

## Como rodar

### Testes

```bash
uv sync                                    # instala dependências travadas (uv.lock)
docker run -d --name pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:16-alpine
uv run pytest --cov                        # testes unitários e de integração, cobertura mínima de 85%
uv run ruff check . && uv run mypy         # lint e tipos
```

Os testes de integração recriam o banco `hospaudit_test` e aplicam as migrações do zero. Para usar
outro servidor: `HOSPAUDIT_TEST_DATABASE_URL=postgresql+psycopg://usuario:senha@host:5432/hospaudit_test`.

### Ambiente completo (Docker Compose)

```bash
cd infra
cp .env.example .env                       # troque as senhas e gere as três chaves (instrução no arquivo)
./scripts/gen-dev-certs.sh                 # CA de dev + certificados do gateway, HOSP-A, HOSP-B e operadora
docker compose up --build
```

Sobe PostgreSQL, Keycloak (`localhost:8080`, realm `hospaudit` já importado), migrações, catálogo
inicial de regras, API, worker e o gateway mTLS em `https://localhost:8443`.

Exemplo — hospital enviando uma conta (client credentials + certificado de cliente):

```bash
# segredo do cliente "hospital-a" no realm de desenvolvimento (infra/keycloak/realm-hospaudit.json)
TOKEN=$(curl -s -u "hospital-a:$HOSPITAL_A_SECRET" \
  -d grant_type=client_credentials \
  http://localhost:8080/realms/hospaudit/protocol/openid-connect/token | jq -r .access_token)

curl --cacert certs/ca.crt --cert certs/hosp-a.crt --key certs/hosp-a.key \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d @conta.json https://localhost:8443/api/v1/accounts
```

Usuários de desenvolvimento (cliente `hospaudit-cli`, *password grant* só no ambiente local):
`auditor1`, `auditor2`, `gestor1`. Antes da primeira conta, o gestor cadastra os prestadores em
`POST /api/v1/admin/hospitals` e a operadora envia contrato, carteirinhas e guias em `/api/v1/operadora/*`.
As senhas e segredos do realm de desenvolvimento estão em `infra/keycloak/realm-hospaudit.json` e
**não podem ser usados fora da máquina local**.

---

## CI/CD

| Workflow | Quando | O que faz |
| --- | --- | --- |
| `ci.yml` | todo PR (e como portão do CD) | ruff, mypy, gitleaks, bandit, pip-audit, SBOM CycloneDX, Trivy (arquivos), pytest com PostgreSQL e cobertura ≥ 85%, `alembic check`, upgrade/downgrade das migrações, build da imagem, Trivy (imagem) e smoke test não-root |
| `cd.yml` | push na `main` → **staging**; tag `vX.Y.Z` → **produção** | roda o CI completo, publica a imagem no GHCR com SBOM e proveniência assinada (SLSA), varre a imagem publicada e faz deploy **por digest** via SSH com migração, health check e rollback automático |
| `codeql.yml` | PR, `main` e semanal | análise estática de segurança (Python e workflows) |
| `dependabot.yml` | semanal | atualiza dependências Python, actions (SHAs) e imagens Docker |

Todas as actions são fixadas por SHA de commit. Para o CD funcionar, configure em
**Settings → Environments** os ambientes `staging` e `production` (este com *required reviewers*) e os
secrets `DEPLOY_SSH_HOST`, `DEPLOY_SSH_USER`, `DEPLOY_SSH_KEY` e `DEPLOY_SSH_KNOWN_HOSTS`. No servidor,
`/opt/hospaudit` precisa ter `docker-compose.prod.yml`, `nginx.conf`, `certs/`, `.env` e `.env.migrate`
(modelos em `infra/deploy/`). A senha do dono do schema fica só no `.env.migrate`, lido apenas pela migração.

---

## Estrutura do Repositório

```text
.
├── .github/                    # CI, CD, CodeQL, Dependabot e templates
├── docs/
│   ├── architecture/           # ADRs e openapi.json
│   ├── compliance/             # Inventário de dados e LGPD
│   └── requirements/           # Documento de requisitos
├── infra/
│   ├── docker-compose.yml      # Ambiente local completo
│   ├── deploy/                 # Compose de servidor e script de deploy do CD
│   ├── keycloak/               # Realm OIDC de desenvolvimento
│   ├── nginx/                  # Gateway TLS/mTLS
│   ├── postgres/               # Papéis com privilégio mínimo
│   ├── scripts/                # Geração de certificados de desenvolvimento
│   └── seed/                   # Catálogo inicial de regras
├── migrations/                 # Alembic (esquema, trilha imutável, privilégios)
├── src/hospaudit/
│   ├── adapters/               # Adaptadores por sistema hospitalar (Tasy 2018/2021)
│   ├── admin/                  # Prestadores, trilha de auditoria, fila morta
│   ├── analytics/              # Indicadores de glosa, tempos e linha de base
│   ├── audit/                  # Pré-auditoria, fila, decisões, contestação, resultado
│   ├── domain/                 # Modelo de dados, enums e máquina de estados
│   ├── ingestion/              # Recepção (push), validação e documentos
│   ├── operadora/              # Contratos, carteirinhas, guias, conferência do XML, pagamento
│   ├── queue/                  # Fila persistente, worker, webhooks e prazos
│   ├── rules_engine/           # Tipos de regra, precedência, API de regras e IA
│   └── security/               # OAuth2/JWT, mTLS, pseudonimização, cripto, trilha, SSRF
├── tests/
│   ├── fixtures/               # Contas sintéticas (sem dados reais)
│   ├── integration/            # Fluxo completo, segurança, contingência, regras e IA
│   └── unit/                   # Regras, adaptadores, XML e segurança
├── Dockerfile                  # Imagem única (API, worker, migrações), usuário não-root
└── pyproject.toml / uv.lock    # Dependências travadas
```

---

## Próximos Passos

O planejamento detalhado em **Sprints** (Backend, IA Cardiovascular, Frontend e Integração) está em
[`docs/ROADMAP.md`](docs/ROADMAP.md), com as decisões de integração em
[`ADR-005`](docs/architecture/ADR-005-frontend-auth-e-governanca-assistencial.md) e a especificação da IA em
[`docs/requirements/proposta-ia-auditoria-cardiovascular.md`](docs/requirements/proposta-ia-auditoria-cardiovascular.md).

- [ ] **Sprint 1:** Destravar autenticação web (Keycloak PKCE + faturista), trava assistencial e base do Frontend + telas do Auditor.
- [ ] **Sprint 2:** Implementar as 3 frentes de IA cardiovascular (`anomaly.py`) e telas de Gestor + Portal do Prestador.
- [ ] **Sprint 3:** Integrar Frontend no Docker/Nginx/CI e executar demonstração ponta a ponta (Tasy + SGU).
- [ ] Validar com a auditora o catálogo de regras (`infra/seed/catalogo-inicial.json`) e o leiaute real de exportação do Tasy.
- [ ] Obter a linha de base do processo manual (RF21) e definir hospedagem/IdP de produção.
