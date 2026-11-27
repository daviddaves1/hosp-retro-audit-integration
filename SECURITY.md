# Política de Segurança e Conformidade (LGPD)

## Proteção de Dados de Saúde (LGPD)

Este repositório segue princípios estritos de privacidade desde a concepção (*Privacy by Design*):

1. **Zero dados reais no repositório:** É terminantemente proibido armazenar dados pessoais identificáveis (PII) ou dados sensíveis de saúde (PHI) reais no código-fonte, histórico do Git, issues ou fixtures de teste.
2. **Isolamento de sistemas (RNF01):** A arquitetura proíbe acesso direto ao banco de dados do sistema hospitalar (Tasy/MV) ou do sistema da operadora (SGU). Toda troca ocorre via APIs autenticadas no modelo *push*.
3. **Pseudonimização e Minimização (RNF03 / RNF04):** Trafegar e exibir apenas o mínimo necessário para a auditoria retrospectiva.
4. **Trilha de Auditoria Imutável (RNF06):** Todo acesso e decisão sobre glosas deve ser registrado de forma imutável.

## Reportando Vulnerabilidades

Caso identifique alguma vulnerabilidade de segurança, vazamento acidental de dados ou falha de controle de acesso:

- **Não** abra uma issue pública com detalhes exploráveis.
- Entre em contato diretamente com os mantenedores do repositório de forma privada para análise e remediação imediata.
