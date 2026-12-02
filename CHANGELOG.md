# Changelog

Todas as mudanças notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere ao [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Unreleased]

### Added (observabilidade)
- Métricas Prometheus pelos Golden Signals: latência e tráfego por rota (template, sem ids), erros 5xx, trabalhos do worker por resultado e saturação da fila (tamanho e espera do trabalho mais antigo). `/metrics` só na rede interna.
- Prometheus (com alertas sobre os quatro sinais) e Grafana com o painel "HospAudit — Golden Signals" provisionado como código, no compose local e na subida do CI.
- A subida do CI confere a coleta pelo Prometheus e o painel no Grafana.
- ADR-006 com a justificativa das métricas.

### Fixed (observabilidade)
- A primeira varredura de prazos do worker roda logo no início (antes dependia de a máquina estar ligada há mais de 1 h).
- `gen-dev-env.sh` acrescenta as variáveis que faltarem num `infra/.env` existente.

### Added (pipeline de CI/CD)
- CI em todo push (qualquer branch) e em todo PR; a `main` e as tags passam pelo CD, que roda o CI completo antes de publicar.
- Etapa "Subida da aplicação": o ambiente completo sobe no runner com Docker Compose e `infra/scripts/e2e_smoke.py` testa o fluxo real pelo gateway mTLS, com tokens do Keycloak (resultado no resumo da execução).
- `infra/scripts/subida-e2e.sh` e `infra/scripts/gen-dev-env.sh` para repetir localmente o que o CI faz.
- ADR-005 com a justificativa de Integração Contínua + Entrega Contínua.

### Changed (pipeline de CI/CD)
- Staging passa a ser o ambiente efêmero do CI; o deploy em produção (SSH) roda em tags `X.Y.Z` ou `vX.Y.Z`, com aprovação manual, e só quando `PRODUCTION_DEPLOY_ENABLED=true`.
- Dependabot ignora versão principal do PostgreSQL e do Keycloak, Python 3.14+ e as linhas ímpares (mainline) do nginx.

### Fixed (pipeline de CI/CD)
- Certificados de desenvolvimento com extensões completas (keyUsage e identificadores de chave): clientes Python 3.13 recusavam a CA antiga.

### Security (análise estática do SonarQube Cloud sobre a 1.0.0)
- `HOSPAUDIT_DATABASE_URL` deixa de ter valor padrão no código (era uma URL sem senha) e passa a ser `SecretStr`; staging e produção recusam subir sem ela.
- Validação do JWT sem leitura prévia do cabeçalho não verificado: a lista de algoritmos do `jwt.decode` é o único filtro.
- A carga inicial (`python -m hospaudit.seed`) só aceita um arquivo `.json` existente.
- Instalação de dependências endurecida no CI e na imagem: `uv sync --locked --no-build --no-install-project` e `uv run --locked --no-build --no-sync` (lock obrigatório, nenhum pacote compilado a partir do código-fonte).

### Fixed
- Versão mínima do FastAPI sobe para 0.121: `Depends(..., scope="function")`, usado em `db.py`, não existe nas versões anteriores que o `pyproject.toml` ainda permitia.

### Changed
- A imagem não empacota mais o projeto: o código vai para `/app/src` (`PYTHONPATH`) e o worker sobe com `python -m hospaudit.queue.worker`.

## [1.0.0]

### Added
- Backend completo em Python 3.13 + FastAPI + PostgreSQL (`src/hospaudit`), cobrindo RF01–RF22 e RNF01–RNF12.
- Recepção de contas no formato canônico e via adaptador Tasy (versões 2018 e 2021), com rejeição motivada e reenvio idempotente.
- Motor de regras parametrizáveis e versionadas (10 tipos), precedência por contrato (RN04), glosa automática para regras fatais e fila do auditor para não fatais.
- Sugestões explicáveis de IA (quantidade atípica por procedimento), sempre dependentes de validação humana.
- Fluxo de auditoria, contestação com anexos, resultado consolidado, conferência do XML TISS e registro de pagamento.
- Indicadores de glosa e tempo de faturamento com comparação à linha de base do processo manual.
- Segurança: OAuth2/OIDC (Keycloak), vínculo com certificado mTLS, RBAC com isolamento por prestador, pseudonimização HMAC, AES-256-GCM em repouso, trilha de auditoria imutável e encadeada, webhooks assinados com proteção contra SSRF.
- Fila de trabalhos no PostgreSQL com reprocessamento, fila morta e alertas de prazo de pagamento.
- Migrações Alembic com papéis de privilégio mínimo no banco.
- Testes unitários e de integração com PostgreSQL real (cobertura mínima de 85%).
- Docker, Docker Compose (Postgres, Keycloak, nginx mTLS, API, worker) e scripts de certificados de desenvolvimento.
- CI/CD no GitHub Actions: lint, tipos, gitleaks, bandit, pip-audit, SBOM, Trivy, CodeQL, testes, imagem assinada com proveniência e deploy por digest com rollback.
- ADRs de arquitetura e inventário de dados para a LGPD.

### Fixed (revisão independente)
- Commit da transação passa a ocorrer antes da resposta HTTP (sem 202 para conta não gravada).
- Endpoints de upload, contestação e XML deixaram de bloquear o event loop.
- Soma das glosas limitada ao total da conta, inclusive com glosa da conta inteira.
- Datas de negócio comparadas no fuso de Brasília (antes, UTC glosava itens legítimos à noite).
- Decisões concorrentes serializadas pela trava da conta; índice único de glosa por ocorrência.
- Conferência do XML com glosa da conta inteira, lote com várias guias e valores não finitos.
- Nova versão de regra preserva a anterior para contas fechadas antes da nova vigência.
- SSRF: só destinos globais; parâmetros SQL fora de logs e da fila morta; trava de job verificada ao concluir.
- Senha do dono do schema separada da API; trilha encadeada por HMAC.

### Changed
- Stack trocada de Java/Spring Boot (proposta inicial) para Python/FastAPI — ver `docs/architecture/ADR-001-stack-python-fastapi.md`.
- Mensageria trocada de RabbitMQ para fila transacional no PostgreSQL — ver `docs/architecture/ADR-002-fila-no-postgresql.md`.

## [0.0.1] - estrutura inicial

### Added
- Estrutura inicial de diretórios (`docs/`, `src/`, `tests/`, `infra/`, `.github/`).
- Documentação inicial no `README.md` com base no Documento de Requisitos (Integração Hospital × Auditoria Retrospectiva).
- Arquivos convencionais de projeto (`LICENSE`, `CONTRIBUTING.md`, `SECURITY.md`, `.gitignore`, `.editorconfig`, template de PR).
