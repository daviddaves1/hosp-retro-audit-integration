# Changelog

Todas as mudanças notáveis neste projeto serão documentadas neste arquivo.

O formato é baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/),
e este projeto adere ao [Versionamento Semântico](https://semver.org/lang/pt-BR/).

## [Unreleased]

## [2.2.2] - 2026-12-03

### Fixed
- Diálogos da interface com texto longo (justificativa, resposta à contestação) passavam da altura
  da tela, cortando o título e os botões sem permitir rolagem. Agora o diálogo para na altura da
  tela e rola, e a caixa de texto cresce até um limite e rola por dentro.
- Barra lateral recolhida: o logo ficava descentralizado e cortado; agora fica num quadrado do
  tamanho do botão e o nome some. O separador do cabeçalho fica centralizado na vertical.
- Teste do formulário de regras com tempo limite maior, porque passava dos 5 s com a suíte inteira
  rodando em paralelo.
- Tempos médios dos indicadores exatos: a API devolvia os dias com 2 casas (etapas de minutos viravam
  "0 dias") e a tela mostrava fração de dia ("23,06 dias"). Agora a API usa 6 casas e a tela mostra
  dias, horas e minutos ("23 dias, 1 h e 26 min"), também na comparação com a linha de base.

## [2.2.1] - 2026-12-03

### Fixed
- Interface em branco na produção: os gateways não incluíam o `mime.types` do nginx, os módulos
  JavaScript saíam como `text/plain` e, com `X-Content-Type-Options: nosniff`, o navegador não os
  executava. O teste de ponta a ponta passa a conferir o tipo dos scripts da interface.
- `scripts/keycloak-web-client.sh` parava antes de chegar ao Keycloak porque o compose de produção
  exige `HOSPAUDIT_IMAGE`, definida só durante o deploy; agora ele a lê do `.current_image`.

## [2.2.0] - 2026-12-03

Interface web servida pelo gateway e IA da pré-auditoria. No servidor que já está no ar, rode uma vez
`scripts/keycloak-web-client.sh` depois do deploy (ver `docs/operacao/producao-aws.md`).

### Added
- Interface web (React + Vite) servida pelo gateway em `/`, na mesma origem da API e do Keycloak,
  com Content-Security-Policy restritiva: fila, detalhe e decisões do auditor (com a evidência das
  sugestões da IA), telas do gestor (regras, indicadores, prestadores, trilha e trabalhos com falha) e
  portal do faturista (contas, glosas, contestação com anexos, resultado e notificações).
- Login das pessoas só pelo client público `hospaudit-web` (Authorization Code + PKCE S256), com token
  só em memória; client e usuário `faturista1` (HOSP-A) também no realm de produção, e
  `infra/deploy/keycloak-web-client.sh` para criá-los com `kcadm.sh` num Keycloak que já existe.
- CI: job do frontend (lint, tipos, conferência com o `openapi.json`, testes, build e `npm audit`),
  que também é portão do CD; CodeQL para JavaScript/TypeScript.
- Roteiro de demonstração `infra/scripts/demo_cardio.sh` (Tasy e SGU por mTLS, histórico de contas
  finalizadas, sugestões da IA, contestação, XML TISS e pagamento), também contra a produção.
- IA da pré-auditoria genérica (S2-IA), 100% local e sempre validada pelo auditor:
  `TherapeuticRedundancyDetector` (`AI_THERAPEUTIC_REDUNDANCY`), `CostEffectivenessDetector`
  (`AI_COST_ALTERNATIVE`) e `PhaseOutlierDetector` (`AI_PHASE_OUTLIER`), reunidos com o detector de
  quantidade no `CompositeAnomalyDetector`, que passa a ser o padrão da pré-auditoria.
- Fase da cirurgia nos itens (`performed_at` e `clinical_phase`, migração `0004` só de expansão), inferida
  pelo setor e pela data quando não vem na conta; catálogo farmacológico e mapa de setores carregados
  pelo seed (exemplo cardiovascular, com códigos e preços fictícios).
- Client OIDC público `hospaudit-web` (PKCE S256) no realm de desenvolvimento e login do faturista do
  hospital pela web; `GET /api/v1/admin/hospitals`, `GET /api/v1/admin/contracts` e código e descrição
  do item nas glosas do portal do prestador.

### Changed
- mTLS obrigatório só nas rotas de máquina (`/accounts`, `/adapters`, `/operadora`), nos gateways de
  desenvolvimento e de produção; o portal do prestador aceita o faturista com token da web, e a API
  continua exigindo o certificado de todo token de sistema.
- O deploy envia o build da interface no pacote (`web/`), e o gateway de produção o monta em
  `/srv/web`.
- Regra `ASSISTENCIAL` não pode ser `FATAL` (API de regras e carga do catálogo).

## [2.1.0] - 2026-12-02

Aplicação em produção na AWS (EC2), implantada pelo CD com aprovação manual.

### Added
- Produção numa VM com Docker (AWS EC2): compose de produção com PostgreSQL, Keycloak em modo produção e Prometheus/Grafana em perfis que podem ser trocados por serviços gerenciados; realm de produção sem segredos no repositório (valores gerados no servidor).
- `infra/deploy/preparar-servidor.sh` (instala o Docker e gera segredos e certificados no servidor), `ensaio-local.sh` (ensaio da produção na própria máquina) e `verifica-producao.sh` (conferência do caminho público ao fim de cada deploy).
- Guia `docs/operacao/producao-aws.md`.

### Changed
- O deploy envia a configuração do repositório a cada versão, roda a carga do catálogo e sobe todos os serviços dos perfis ativos; o servidor baixa a imagem do GHCR com o token temporário do job.
- Gateway de produção expõe só `/realms/` e `/resources/` do Keycloak (console de administração e realm master ficam fora).

### Fixed
- Gateway de produção não subia em contêiner só leitura: todos os diretórios temporários do nginx ficam no `/tmp`.
- Configurações de produção montadas como pastas (não arquivo a arquivo) e serviços com configuração montada recriados a cada deploy, para lerem a versão nova.
- CI na organização: o gitleaks roda pela CLI open source (binário conferido por SHA-256), porque a `gitleaks-action` exige licença em repositórios de organização.

## [2.0.0] - 2026-12-01

Versão de manutenção e entrega: segurança da análise estática, pipeline de CI/CD com subida da
aplicação, observabilidade e refatorações. Detalhes em `docs/manutencao/leitura-de-codigo-e-divida-tecnica.md`.

### Added
- CI em todo push (qualquer branch) e em todo PR; a `main` e as tags passam pelo CD, que roda o CI completo antes de publicar (ADR-005).
- Etapa "Subida da aplicação": o ambiente completo sobe no runner com Docker Compose e `infra/scripts/e2e_smoke.py` testa o fluxo real pelo gateway mTLS, com tokens do Keycloak, e confere Prometheus e Grafana. O resultado aparece no resumo da execução.
- `infra/scripts/subida-e2e.sh` e `infra/scripts/gen-dev-env.sh` para repetir localmente o que o CI faz.
- Observabilidade pelos Golden Signals (ADR-006): latência e tráfego por rota, erros 5xx, trabalhos do worker por resultado e saturação da fila; Prometheus com alertas e Grafana com painel provisionado como código.
- Documento de leitura de código por checklist, análise estática e quadro de dívida técnica.

### Changed
- Refatorações sem mudança de comportamento, com testes de caracterização:
  - *Extract Function* em `run_pre_audit` (complexidade 19 → 6);
  - *Consolidate Duplicate Conditional Fragments* + *Extract Function* em `parse_guide` (23 → 8);
  - *Replace Conditional with Polymorphism* no despacho de trabalhos do worker;
  - regra de acesso à conta encapsulada em `load_account_for_reading` e *Replace Magic Literal* nos indicadores da IA.
- Staging passa a ser o ambiente efêmero do CI; o deploy em produção (SSH) roda em tags `X.Y.Z` ou `vX.Y.Z`, com aprovação manual, e só quando `PRODUCTION_DEPLOY_ENABLED=true`.
- A imagem não empacota mais o projeto: o código vai para `/app/src` (`PYTHONPATH`) e o worker sobe com `python -m hospaudit.queue.worker`.
- Dependabot ignora versão principal do PostgreSQL e do Keycloak, Python 3.14+ e as linhas ímpares (mainline) do nginx.
- Versão do projeto alinhada às tags (`pyproject.toml`, `/health/ready` e OpenAPI diziam 0.1.0).

### Fixed
- `CORSMiddleware` passa a ser o middleware mais externo, como recomenda o SonarQube: cabeçalhos CORS valem para toda resposta, inclusive erros.
- Versão mínima do FastAPI sobe para 0.121: `Depends(..., scope="function")`, usado em `db.py`, não existe nas versões anteriores.
- A primeira varredura de prazos do worker roda logo no início (antes dependia de a máquina estar ligada há mais de 1 h).
- Certificados de desenvolvimento com extensões completas (keyUsage e identificadores de chave): clientes Python 3.13 recusavam a CA antiga.
- Teste da imagem no CI com `/tmp` em tmpfs, como nos composes.

### Security
- `HOSPAUDIT_DATABASE_URL` deixa de ter valor padrão no código (era uma URL sem senha) e passa a ser `SecretStr`; staging e produção recusam subir sem ela.
- Validação do JWT sem leitura prévia do cabeçalho não verificado: a lista de algoritmos do `jwt.decode` é o único filtro.
- A carga inicial (`python -m hospaudit.seed`) só aceita um arquivo `.json` existente.
- Dependências travadas e sem compilação no CI e na imagem: `uv sync --locked --no-build --no-install-project` e `uv run --locked --no-build --no-sync`.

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
