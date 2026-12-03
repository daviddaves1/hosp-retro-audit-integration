# ADR-005 — Pipeline de CI/CD: Integração Contínua em todo commit e Entrega Contínua

- **Status:** aceita
- **Data:** 2026-11-30

## Contexto

O sistema decide glosas e, com isso, o valor pago a hospitais. Uma versão com defeito em produção
pode reter pagamento devido ou liberar pagamento indevido. Ao mesmo tempo, o grupo precisa de
retorno rápido a cada mudança e de evidência de que a aplicação sobe e funciona de ponta a ponta,
não só de que os testes unitários passam.

Há duas formas de levar o "CD" até produção:

- **Entrega Contínua (Continuous Delivery):** todo commit na `main` gera um artefato pronto para
  produção, mas a ida para produção é uma decisão humana (um clique de aprovação).
- **Implantação Contínua (Continuous Deployment):** todo commit que passa no pipeline vai para
  produção automaticamente, sem intervenção humana.

## Decisão

**Integração Contínua em todo commit e todo PR, e Entrega Contínua para produção.**

| Evento | O que roda |
| --- | --- |
| push em qualquer branch | CI completo (`ci.yml`) |
| pull request | CI completo, com o resultado no PR (com a `main` protegida, bloqueia o merge se falhar) |
| push na `main` | CD (`cd.yml`): CI completo → publica a imagem no GHCR com SBOM e proveniência assinada |
| tag `X.Y.Z` | o mesmo → deploy em produção **após aprovação manual** no environment `production` |

Etapas do CI, nesta ordem (cada uma só roda se a anterior passou):

1. **Lint e tipos:** ruff e mypy.
2. **Segurança:** gitleaks (segredos no histórico), bandit (SAST), pip-audit (dependências
   vulneráveis), SBOM CycloneDX e Trivy nos arquivos.
3. **Testes:** pytest com PostgreSQL real, cobertura mínima de 85%, `alembic check` e
   upgrade/downgrade das migrações.
4. **Imagem:** build, varredura Trivy e smoke test do usuário não-root.
5. **Subida da aplicação:** o ambiente completo sobe dentro do runner com Docker Compose
   (PostgreSQL, Keycloak, migração, catálogo de regras, API, worker e gateway nginx com mTLS) e o
   script `infra/scripts/e2e_smoke.py` percorre o fluxo real: tokens emitidos pelo Keycloak,
   recusa sem certificado e sem token, cadastro do prestador, envio da conta pelo hospital com
   mTLS, pré-auditoria feita pelo worker, conta na fila do auditor e integridade da trilha de
   auditoria. O resultado aparece como tabela no resumo da execução no GitHub. Esse ambiente
   efêmero faz o papel de **staging**: é criado do zero a cada execução e destruído no final.

Por que Entrega e não Implantação Contínua:

- **Risco financeiro e regulatório:** uma regra de glosa errada afeta pagamentos reais. A
  aprovação manual coloca uma pessoa responsável entre o artefato testado e a produção, o que
  também atende à exigência da operadora de que o sistema "não pode ter fragilidade".
- **Janela de implantação:** hospitais e operadora integram por push; trocar a versão no meio do
  fechamento de faturamento é indesejável. A aprovação permite escolher o momento.
- **Mudanças de banco:** migrações rodam antes da troca de versão; a aprovação garante que alguém
  confirmou que a migração é compatível com a versão anterior (expandir/contrair).
- **Sem perder automação:** tudo até a produção é automático e o artefato aprovado é exatamente o
  digest que passou pelo pipeline (nada é reconstruído). Passar para Implantação Contínua no
  futuro é só retirar a exigência de aprovação do environment.

## Consequências

- O deploy em produção (`deploy-production`) é feito por SSH num servidor Linux com Docker
  (AWS EC2 no projeto; passo a passo em `docs/operacao/producao-aws.md`),
  usando a imagem por digest, com migração, health check e rollback automático
  (`infra/deploy/deploy.sh`). Ele fica desligado até existir um servidor: basta criar a variável
  `PRODUCTION_DEPLOY_ENABLED=true` e os secrets do environment `production`. Como o pipeline só
  conhece "um host SSH com Docker", trocar de provedor (AWS, Azure, VM da faculdade) é trocar os
  secrets, sem mudar código.
- O CI roda duas vezes num commit de branch com PR aberto (evento `push` e evento
  `pull_request`). É o custo de atender "todo commit" e "todo PR" com resultados visíveis nos dois
  lugares; execuções antigas da mesma branch são canceladas quando chega um commit novo.
- A subida efêmera usa o realm e os certificados de **desenvolvimento**, gerados a cada execução
  (`gen-dev-env.sh` e `gen-dev-certs.sh`); nenhum segredo real entra no pipeline.
