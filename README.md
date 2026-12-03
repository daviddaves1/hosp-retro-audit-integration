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
[pipeline de CI/CD](docs/architecture/ADR-005-pipeline-ci-cd.md) ·
[observabilidade](docs/architecture/ADR-006-observabilidade-golden-signals.md) ·
[frontend, faturista e governança assistencial](docs/architecture/ADR-007-frontend-auth-e-governanca-assistencial.md) ·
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
| RF09 · RNF11 IA explicável, sempre validada por humano: quantidade atípica, redundância terapêutica, alternativa mais barata e fase da cirurgia (genérica; exemplo cardiovascular nos dados) | `rules_engine/anomaly.py`, `rules_engine/clinical_phase.py`, `infra/seed/catalogo-farmacologico.json`, [proposta](docs/requirements/proposta-ia-auditoria-cardiovascular.md) |
| RF10–RF11 cadastro e versionamento de regras | `/api/v1/rules`; contratos para o escopo `CONTRACT` em `GET /api/v1/admin/contracts` |
| RF12–RF14 fila priorizada, análise, documentos sem acesso ao prontuário | `/api/v1/audit/*`, `POST /accounts/{id}/documents` |
| RF15–RF17 notificação, contestação, resultado consolidado | `/api/v1/provider/*` (sistema do hospital com mTLS ou faturista pela web; cada glosa traz código e descrição do item) |
| Cadastro e consulta de prestadores (gestor) | `GET`/`POST /api/v1/admin/hospitals`, `PATCH /api/v1/admin/hospitals/{code}` |
| RF18 conferência do XML TISS | `POST /api/v1/operadora/xml-conference` |
| RF19–RF21 marcos de tempo, indicadores, linha de base | `/api/v1/analytics/*` |
| RF22 · RNF10 contingência (fila, reprocessamento, alertas de prazo) | `queue/`, `/api/v1/admin/jobs/dead`, `/api/v1/audit/alerts` |
| RNF01–RNF06 segurança e LGPD | `security/`, `infra/`, [ADR-003](docs/architecture/ADR-003-modelo-de-seguranca.md) |
| RNF07–RNF08 TISS como contrato, adaptador por versão | `ingestion/schemas.py`, `adapters/tasy.py` |

A especificação completa dos endpoints fica em `/docs` (Swagger) com a API rodando em
desenvolvimento, e exportada em [`docs/architecture/openapi.json`](docs/architecture/openapi.json).

---

## Como rodar

### Testes (só precisa de um PostgreSQL)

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
bash infra/scripts/gen-dev-env.sh          # infra/.env com senhas e chaves aleatórias (não sobrescreve)
bash infra/scripts/gen-dev-certs.sh        # CA de dev + certificados do gateway, HOSP-A, HOSP-B e operadora
docker compose -f infra/docker-compose.yml up --build
```

Para conferir tudo de uma vez (o mesmo que o CI faz na etapa "Subida da aplicação"): sobe o
ambiente, roda o teste de ponta a ponta pelo gateway mTLS e derruba no final.

```bash
uv sync && bash infra/scripts/subida-e2e.sh   # KEEP=1 deixa o ambiente no ar
```

Sobe PostgreSQL, Keycloak (`localhost:8080`, realm `hospaudit` já importado), migrações, catálogo
inicial de regras, API, worker, o gateway mTLS em `https://localhost:8443`, o Prometheus em
`http://localhost:9090` e o Grafana em `http://localhost:3000` (usuário `admin`, senha
`GRAFANA_ADMIN_PASSWORD` do `infra/.env`), já com o painel **HospAudit — Golden Signals**. Se a
porta 3000 ou 9090 já estiver ocupada, defina `GRAFANA_PORT` ou `PROMETHEUS_PORT` no `infra/.env`.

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
`auditor1`, `auditor2`, `gestor1`. A interface web usa outro cliente, o `hospaudit-web`: público,
Authorization Code + PKCE S256, sem *password grant*, com redirecionamento só para o servidor de
desenvolvimento (`http://localhost:5173`) e o gateway (`https://localhost:8443`). O token desse cliente
leva só os papéis das telas (`AUDITOR`, `GESTOR`, `HOSPITAL`). O faturista `faturista1` (papel
`HOSPITAL`, prestador `HOSP-A`) entra só por esse cliente e usa o portal `/api/v1/provider/*` sem
certificado. As rotas de integração (`/accounts`, `/adapters`, `/operadora`) continuam exclusivas dos
sistemas, com mTLS. Antes da primeira conta, o gestor cadastra os prestadores em
`POST /api/v1/admin/hospitals` e a operadora envia contrato, carteirinhas e guias em `/api/v1/operadora/*`.
As senhas e segredos do realm de desenvolvimento estão em `infra/keycloak/realm-hospaudit.json` e
**não podem ser usados fora da máquina local**.

### Interface web e demonstração (ambiente local)

Com o ambiente no ar (`KEEP=1 bash infra/scripts/subida-e2e.sh`), na raiz do repositório:

```bash
cd frontend && npm ci && npm run build:local && cd ..   # interface servida pelo gateway local
bash infra/scripts/demo_cardio.sh preparar             # Tasy e SGU simulados: histórico + 3 contas suspeitas
```

Abra `https://localhost:8443` (o navegador avisa que o certificado é da CA de desenvolvimento) e entre
com `auditor1`, `faturista1` ou `gestor1`. Para trabalhar na interface com recarga automática, use
`cd frontend && npm run dev` e abra `http://localhost:5173`.

Depois da parte da web (auditor decide e conclui, faturista aceita ou contesta, auditor responde):

```bash
bash infra/scripts/demo_cardio.sh xml     # XML divergente e depois o corrigido
bash infra/scripts/demo_cardio.sh pagar   # pagamento
bash infra/scripts/demo_cardio.sh tudo    # ensaio completo pela API, sem ninguém na tela
```

- Cada `preparar` cria uma rodada nova, com contas e guias novas, então dá para repetir.
- Para zerar o ambiente local: `docker compose -f infra/docker-compose.yml down -v`.
- **Cuidado:** com as variáveis `DEMO_HOST`, `DEMO_CERTS_DIR` e `DEMO_SECRETS_FILE` definidas, o
  `demo_cardio` manda os dados para a **produção**. Use um terminal sem elas para o ambiente local.
  A demonstração contra a produção está na seção 5.1 de
  [`docs/operacao/producao-aws.md`](docs/operacao/producao-aws.md).
- O passo a passo de cada perfil e a demonstração completa estão em
  [`docs/operacao/roteiros-de-uso.md`](docs/operacao/roteiros-de-uso.md).

---

## Observabilidade

API e worker expõem métricas Prometheus organizadas pelos quatro Golden Signals: latência
(histograma por rota), tráfego, erros (5xx) e saturação da fila de pré-auditoria (tamanho e espera
do trabalho mais antigo). O Prometheus coleta pela rede interna (`/metrics` não passa pelo
gateway), avalia alertas sobre os quatro sinais e o Grafana mostra o painel provisionado como
código em `infra/observability/`. Justificativa de cada métrica em
[ADR-006](docs/architecture/ADR-006-observabilidade-golden-signals.md).

---

## CI/CD

Integração Contínua em todo commit e todo PR; Entrega Contínua para produção (aprovação manual).
A justificativa está em [ADR-005](docs/architecture/ADR-005-pipeline-ci-cd.md).

| Workflow | Quando | O que faz |
| --- | --- | --- |
| `ci.yml` | push em qualquer branch, todo PR e como portão do CD | ruff, mypy, gitleaks, bandit, pip-audit, SBOM CycloneDX, Trivy (arquivos), pytest com PostgreSQL e cobertura ≥ 85%, `alembic check`, upgrade/downgrade das migrações, build da imagem, Trivy (imagem), smoke test não-root e **subida do ambiente completo** com teste de ponta a ponta |
| `cd.yml` | push na `main`; tag `X.Y.Z` | roda o CI completo, publica a imagem no GHCR com SBOM e proveniência assinada (SLSA) e, numa tag, faz o deploy em **produção** por digest via SSH, com aprovação manual, migração, health check e rollback automático |
| `codeql.yml` | PR, `main` e semanal | análise estática de segurança (Python e workflows) |
| `dependabot.yml` | semanal | atualiza dependências Python, actions (SHAs) e imagens Docker |

Todas as actions são fixadas por SHA de commit. O deploy em produção roda numa VM com Docker
(AWS EC2 no projeto), com PostgreSQL, Keycloak e observabilidade no mesmo compose, cada um num
perfil que dá para trocar por serviço gerenciado. Ele fica desligado até a VM existir. O passo a
passo (criar a máquina, `infra/deploy/preparar-servidor.sh`, secrets do environment `production`
e a variável `PRODUCTION_DEPLOY_ENABLED`) está em
[docs/operacao/producao-aws.md](docs/operacao/producao-aws.md). Para ensaiar a produção na
própria máquina: `bash infra/deploy/ensaio-local.sh`.

Os roteiros de uso de cada perfil (auditor, faturista e gestor), dos sistemas simulados (Tasy e SGU) e
da demonstração completa estão em [docs/operacao/roteiros-de-uso.md](docs/operacao/roteiros-de-uso.md).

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
│   ├── observability/          # Prometheus (coleta e alertas) e Grafana (painel Golden Signals)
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

O planejamento detalhado em **Sprints** (Backend, IA da pré-auditoria, Frontend e Integração) está em
[`docs/ROADMAP.md`](docs/ROADMAP.md), com as decisões de integração em
[`ADR-007`](docs/architecture/ADR-007-frontend-auth-e-governanca-assistencial.md) e a especificação da IA em
[`docs/requirements/proposta-ia-auditoria-cardiovascular.md`](docs/requirements/proposta-ia-auditoria-cardiovascular.md).

- [x] **Sprint 1:** autenticação web (Keycloak PKCE + faturista), trava assistencial, base do Frontend e telas do Auditor.
- [x] **Sprint 2:** as 3 frentes de IA (`anomaly.py`, genéricas, com o exemplo cardiovascular nos dados), telas do Gestor e Portal do Prestador.
- [x] **Sprint 3:** Frontend servido pelo gateway (dev e produção), CI do frontend e demonstração ponta a ponta (Tasy + SGU simulados), em produção desde a 2.2.0.
- [ ] Validar com a auditora o catálogo de regras (`infra/seed/catalogo-inicial.json`) e o catálogo farmacológico, e obter o leiaute real de exportação do Tasy.
- [ ] Obter a linha de base do processo manual (RF21).
- [ ] Definir o IdP e a custódia das chaves para uma produção real (hoje: Keycloak e chaves na própria VM da AWS).
