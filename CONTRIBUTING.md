# Guia de Contribuição

Obrigado por contribuir para o projeto **Integração Hospital × Auditoria Retrospectiva**.

## Regra Crítica de LGPD e Dados Sensíveis

Este projeto lida com o domínio de saúde suplementar (dados pessoais sensíveis conforme LGPD, art. 5º, II e art. 11).

- **NUNCA** commite dados reais de pacientes, beneficiários, prontuários, números reais de carteirinhas, CPFs, CRMs reais vinculados a atendimentos ou arquivos XML/PDF originais de hospitais/operadoras.
- Utilize exclusivamente **dados fictícios ou devidamente anonimizados** em `tests/fixtures/` e exemplos de documentação.
- Nunca inclua credenciais, chaves privadas, certificados ou tokens em commits (o CI roda o gitleaks em todo o histórico).

## Ambiente de Desenvolvimento

```bash
uv sync                                  # Python 3.13 e dependências travadas
docker run -d --name pg -e POSTGRES_PASSWORD=postgres -p 5432:5432 postgres:16-alpine
uv run pytest --cov                      # precisa passar com cobertura >= 85%
uv run ruff check . && uv run ruff format --check . && uv run mypy
```

- Mudou um modelo em `src/hospaudit/domain/models.py`? Gere a migração com
  `HOSPAUDIT_MIGRATION_DATABASE_URL=... uv run alembic revision --autogenerate -m "descricao"`, revise o arquivo e
  confira com `uv run alembic check`. Migrações devem ser compatíveis com a versão anterior (expandir/contrair).
- Nova verificação de auditoria? Se cabe em um tipo existente, é só cadastrar a regra (`/api/v1/rules`).
  Se precisa de um tipo novo, implemente em `rules_engine/kinds.py` com testes em `tests/unit/test_rule_kinds.py`.
- Novo sistema hospitalar ou versão? Crie um adaptador em `src/hospaudit/adapters/` e registre-o.

## Fluxo de Trabalho e Branches

Utilize nomes de branches descritivos seguindo o padrão:
- `feat/<descricao-curta>` — novas funcionalidades
- `fix/<descricao-curta>` — correções de bugs
- `docs/<descricao-curta>` — documentação e especificações
- `refactor/<descricao-curta>` — refatorações sem alteração de comportamento
- `chore/<descricao-curta>` — manutenção, estrutura e configuração

A `main` deve ser protegida (PR obrigatório com o CI verde). Push na `main` faz deploy em staging;
tags `vX.Y.Z` fazem deploy em produção após aprovação.

## Padrão de Commits (Conventional Commits)

Escreva mensagens de commit seguindo o padrão [Conventional Commits](https://www.conventionalcommits.org/):
- `feat: ...`
- `fix: ...`
- `docs: ...`
- `test: ...`
- `refactor: ...`
- `chore: ...`

## Checklist para Pull Requests

- [ ] O código respeita o isolamento entre sistemas (sem acesso direto a bancos de dados externos — RNF01).
- [ ] Nenhum dado real de paciente, segredo ou credencial foi incluído.
- [ ] Testes unitários e/ou de integração cobrem as alterações relevantes.
- [ ] A documentação foi atualizada quando necessário.
