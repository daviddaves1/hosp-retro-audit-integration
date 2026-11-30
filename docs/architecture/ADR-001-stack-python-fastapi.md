# ADR-001 — Stack: Python 3.13 + FastAPI + PostgreSQL

- **Status:** aceita
- **Data:** 2026-11-27

## Contexto

A proposta inicial (apresentada em reunião) era Java 21 + Spring Boot, por ser a stack que parte da
equipe já usa. Na implementação, dois fatos pesaram:

1. O esqueleto do repositório já seguia layout Python (`src/rules_engine`, `tests/unit`,
   `tests/fixtures`, `.gitignore` com Python em primeiro lugar).
2. O backend precisava ser entregue **testado de ponta a ponta**, inclusive contra PostgreSQL real.
   O ambiente onde ele foi construído não tinha acesso ao Maven Central, mas tinha ao PyPI; um projeto
   Spring sem compilar nem testar seria uma entrega de risco.

## Decisão

- **Python 3.13 + FastAPI** para a API: validação declarativa com Pydantic (o `extra="forbid"` é a
  base da minimização de dados da LGPD) e OpenAPI gerado automaticamente.
- **SQLAlchemy 2 + Alembic** para persistência e migrações versionadas.
- **PostgreSQL 16** como banco único (dados, fila de trabalhos e trilha de auditoria — ver ADR-002).
- **uv** para dependências travadas com hash (`uv.lock`), reprodutíveis no CI e na imagem.
- **Keycloak** como provedor OAuth2/OIDC no ambiente local (qualquer IdP OIDC serve em produção).

## Consequências

- A arquitetura (hexagonal, módulos, regras como dados) é a mesma que seria em Spring; a troca de
  linguagem não muda o desenho nem os requisitos atendidos.
- Quem conhece Spring encontra equivalentes diretos: `Depends` ≈ injeção de dependência,
  routers ≈ controllers, Pydantic ≈ Bean Validation, Alembic ≈ Flyway.
- Se a equipe decidir migrar para Spring, os contratos (OpenAPI em `docs/architecture/openapi.json`),
  o modelo de dados (migrações) e os testes de integração servem de especificação executável.
