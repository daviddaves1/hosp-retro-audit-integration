# Guia de Contribuição

Obrigado por contribuir para o projeto **Integração Hospital × Auditoria Retrospectiva**.

## Regra Crítica de LGPD e Dados Sensíveis

Este projeto lida com o domínio de saúde suplementar (dados pessoais sensíveis conforme LGPD, art. 5º, II e art. 11).

- **NUNCA** commite dados reais de pacientes, beneficiários, prontuários, números reais de carteirinhas, CPFs, CRMs reais vinculados a atendimentos ou arquivos XML/PDF originais de hospitais/operadoras.
- Utilize exclusivamente **dados fictícios ou devidamente anonimizados** em `tests/fixtures/` e exemplos de documentação.
- Nunca inclua credenciais, chaves privadas, certificados ou tokens em commits.

## Fluxo de Trabalho e Branches

Utilize nomes de branches descritivos seguindo o padrão:
- `feat/<descricao-curta>` — novas funcionalidades
- `fix/<descricao-curta>` — correções de bugs
- `docs/<descricao-curta>` — documentação e especificações
- `refactor/<descricao-curta>` — refatorações sem alteração de comportamento
- `chore/<descricao-curta>` — manutenção, estrutura e configuração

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
