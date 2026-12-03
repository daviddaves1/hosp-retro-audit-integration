# ADR-007 — Autenticação do Frontend Web, Acesso do Faturista e Governança Assistencial

- **Status:** proposta
- **Data:** 2026-12-02
- **Numeração:** proposta como ADR-005, renumerada para ADR-007 porque o 005 já é o
  [pipeline de CI/CD](ADR-005-pipeline-ci-cd.md).

## Contexto

Com o backend de pré-auditoria concluído (`feat/backend-pre-auditoria`), a próxima etapa é integrar o
frontend web para os perfis humanos (**Auditor**, **Gestor** e **Faturista do Hospital**) e evoluir a
IA de pré-auditoria para o cenário cardiovascular. Ao revisar o código atual (`infra/nginx/nginx.conf`,
`infra/keycloak/realm-hospaudit.json`, `src/hospaudit/security/auth.py` e
`src/hospaudit/rules_engine/api.py`), foram identificados três pontos arquiteturais que precisam de
decisão explícita:

1. **Login no navegador (SPA):** o realm Keycloak atual só possui clientes máquina-a-máquina
   (`client_credentials`) e `hospaudit-cli` (*password grant*), sem client público com Authorization
   Code + PKCE.
2. **Portal do Faturista × mTLS:** hoje o `nginx.conf` exige certificado mTLS em `/api/v1/provider/*`
   e `auth.py` exige vínculo mTLS para qualquer token com `Role.HOSPITAL`, o que impede um faturista
   humano de usar o portal web no navegador comum.
3. **Glosa assistencial × glosa administrativa fatal:** como a auditoria é retrospectiva (pós-alta),
   erros administrativos objetivos (`Severity.FATAL`) têm impacto financeiro com contestação
   garantida antes do XML e podem permanecer automáticos (`AUTO_FATAL`). Já glosas `ASSISTENCIAL` e
   sugestões da IA (`origin=AI`) envolvem julgamento clínico e devem sempre passar pelo auditor —
   porém hoje `RuleBody._check` não bloqueia o cadastro de regra `ASSISTENCIAL` como `FATAL`.

## Decisão

1. **Client OIDC `hospaudit-web` (Authorization Code + PKCE S256):**
   - Adicionar `hospaudit-web` (`publicClient: true`, `standardFlowEnabled: true`) no realm Keycloak
     com mapper de audiência `hospaudit-api`.
   - Em Docker/produção, servir o build do frontend pelo próprio gateway `nginx` em `/` (mesma origem
     da API em `https://localhost:8443`), eliminando CORS fora do ambiente de desenvolvimento local.
2. **Separação de autenticação Sistema × Faturista Humano:**
   - Manter **mTLS estrito** nas rotas de integração máquina-a-máquina (`/api/v1/accounts`,
     `/api/v1/adapters` e `/api/v1/operadora`).
   - Permitir que o **faturista humano** autentique via OIDC/PKCE (usuário com `hospital_code` no
     token) e acesse `/api/v1/provider/*` pelo navegador, mantendo o isolamento estrito por
     `hospital_code` (`own_account`) e trilha imutável.
3. **Trava de governança em `RuleBody._check` (`rules_engine/api.py`):**
   - Recusar criação/versionamento de regra com `glosa_type == ASSISTENCIAL` e `severity == FATAL`.
   - Manter `src/hospaudit/audit/pre_audit.py` inalterado: contas limpas seguem para `FINALIZED`,
     regras administrativas `FATAL` seguem `AUTO_FATAL`, e 100% das ocorrências assistenciais e de IA
     vão para a fila do auditor.

## Consequências

- Os 3 perfis humanos operam pelo navegador sem expor segredos de máquina nem certificados privados.
- A segurança RNF01/RNF02 das integrações Tasy e SGU permanece intacta.
- A garantia de que nenhuma glosa assistencial ou sugestão de IA ocorre sem aval humano deixa de ser
  apenas convenção de seed e passa a ser regra imposta pelo backend.
