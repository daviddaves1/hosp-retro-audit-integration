# HospAudit · frontend web

Interface do auditor, do gestor e do faturista do hospital. React + TypeScript + Vite + Tailwind +
shadcn/ui + TanStack Query + React Router + `oidc-client-ts`.

## Rodar em desenvolvimento

Precisa do Node 22 ou mais novo e do ambiente do backend no ar (Keycloak em `localhost:8080` e
gateway em `localhost:8443`, ver o README da raiz).

```bash
npm ci
npm run dev        # http://localhost:5173
```

- `/api` vai para o gateway (`https://localhost:8443`) pelo proxy do Vite, conferindo o certificado
  com a CA de dev em `infra/certs/ca.crt` (gerada por `infra/scripts/gen-dev-certs.sh`).
- O login usa o client público `hospaudit-web` (Authorization Code + PKCE S256). Usuários de teste
  estão no realm de desenvolvimento (`infra/keycloak/realm-hospaudit.json`).

## Comandos

| Comando                 | O que faz                                                                   |
| ----------------------- | --------------------------------------------------------------------------- |
| `npm run lint`          | ESLint (regras estritas com tipos) e Prettier                               |
| `npm run typecheck`     | TypeScript estrito                                                          |
| `npm test`              | Vitest + Testing Library                                                    |
| `npm run build`         | build de produção em `dist/`                                                |
| `npm run gen:api`       | regenera `src/api/schema.d.ts` a partir de `docs/architecture/openapi.json` |
| `npm run gen:api:check` | falha se os tipos estiverem desatualizados em relação ao `openapi.json`     |

## Decisões

- **Token só em memória.** Nada de token ou dado de conta em `localStorage`. O `sessionStorage`
  guarda só o estado temporário do redirecionamento de login (state e verificador do PKCE). Ao
  recarregar a página, o app volta ao Keycloak, que reconhece a sessão sem pedir a senha.
- **A interface não decide acesso.** Os papéis do token (`realm_access.roles`) só montam menus e
  rotas; quem confere assinatura, audiência e papéis em cada chamada é a API.
- **Cliente único da API** (`src/api/client.ts`): tipado pelo `openapi.json`, injeta o Bearer e
  converte `application/problem+json` em `ApiError` (título, detalhe e erros de campo, sem detalhes
  internos). Erros 4xx não são repetidos automaticamente.
- **Sem `.env` versionado.** Em dev o issuer é o Keycloak local; em produção é a própria origem
  (`/realms/hospaudit` pelo gateway). `VITE_OIDC_AUTHORITY` e `VITE_OIDC_CLIENT_ID` sobrescrevem.
- `src/components/ui/` é código do shadcn/ui, mantido como vem do registro (`npx shadcn@latest add`).
