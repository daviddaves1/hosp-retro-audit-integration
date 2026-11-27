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

## Contexto, Escopo e Fluxo Proposto

Atualmente, a auditoria retrospectiva ocorre no papel após a alta e antes do envio do XML TISS, sem registro sistêmico das decisões, sem rastreabilidade e com alto retrabalho. Como o valor presente no XML gerado já é reconhecido formalmente — exigindo justificativa à ANS em caso de divergência entre cobrado e pago —, **a auditoria precisa ocorrer antes da geração do XML**.

### Escopo
- **Dentro do escopo:** Receber a conta hospitalar fechada (modelo *push*), auditá-la automaticamente por regras parametrizáveis, apoiar o auditor nos itens que exigem análise humana, registrar glosas com justificativa (administrativas ou assistenciais), gerenciar contestações e devolver o resultado consolidado ao hospital.
- **Fora do escopo:** A emissão da conta pelo sistema hospitalar e a execução financeira do pagamento em si.

### Fluxo Proposto
```text
[Hospital (Tasy / MV)]
   │ 1. Alta e conta fechada (modelo push, antes do XML TISS)
   ▼
[Plataforma de Pré-Auditoria (API TISS)]
   │ 2. Identifica contrato pela carteirinha e aplica regras (locais/nacionais) + IA
   ├──► Regra fatal ──────────────────────► Glosa automática com justificativa
   └──► Regra não fatal / Sugestão de IA ─► Fila do Auditor (confirma / descarta / justifica)
   │ 3. Notifica hospital (aceita ou contesta com anexos)
   ▼
[Hospital gera XML TISS já ajustado] ──► [SGU confere e realiza pagamento]
```

---

## Pilares Arquiteturais

- **Isolamento e Segurança (RNF01 / RNF02):** Nenhum sistema acessa diretamente o banco de dados ou abre portas do outro. O hospital envia a conta via API (modelo *push*) com autenticação mútua (certificado ou OAuth2 por hospital) e criptografia em trânsito (TLS) e em repouso.
- **Interoperabilidade e Adaptadores (RNF07 / RNF08 / RNF09):** Uso do padrão **TISS (ANS)** como contrato de dados, com adaptadores isolados por sistema/versão hospitalar (ex.: Tasy 2018/2021, MV) e avaliação futura de HL7 FHIR para documentos clínicos de suporte.
- **Privacidade e LGPD (RNF03 / RNF04 / RNF05 / RNF06):** Tratamento como dados pessoais sensíveis de saúde (art. 5º, II e art. 11 da LGPD), trafegando o mínimo necessário, com pseudonimização do beneficiário na análise, controle de acesso por perfil (RBAC) e trilha de auditoria imutável.
- **Motor de Regras e IA Responsável (RF06–RF11 / RNF11):** Separação clara entre **regras fatais** (glosa automática) e **regras não fatais** (decisão humana), versionamento de regras por escopo (nacional, operadora, contrato) e apoio de IA apenas como sugestão explicável validada pelo auditor.
- **Resiliência e Prazos (RF22 / RNF10):** Comunicação assíncrona com enfileiramento e reprocessamento automático em caso de indisponibilidade, priorizando contas próximas da data limite de pagamento.

---

## Estrutura do Repositório

```text
.
├── .github/                  # Templates de PR, issues e workflows de CI/CD
├── docs/
│   ├── architecture/         # ADRs, diagramas de fluxo e decisões arquiteturais
│   ├── compliance/           # Diretrizes LGPD, padrão TISS/ANS e controles de segurança
│   └── requirements/         # Documento de requisitos, regras de negócio e modelo de dados
├── infra/                    # Infraestrutura como código, containers e ambientes
├── src/
│   ├── adapters/             # Adaptadores isolados por sistema hospitalar (Tasy, MV)
│   ├── analytics/            # Indicadores de glosa, tempo de faturamento e linha de base
│   ├── audit/                # Fila priorizada, revisão do auditor e fluxo de contestação
│   ├── ingestion/            # Recepção (push), validação estrutural TISS e vinculação de guias
│   ├── queue/                # Contingência, filas assíncronas e alertas de prazo
│   ├── rules_engine/         # Motor de pré-auditoria, versionamento de regras e apoio de IA
│   └── security/             # Autenticação mútua, RBAC, pseudonimização e trilha imutável
├── tests/
│   ├── fixtures/             # Contas fictícias/anonimizadas e matriz de cenários (sem dados reais)
│   ├── integration/          # Testes de integração entre módulos e contratos TISS
│   └── unit/                 # Testes unitários
├── CHANGELOG.md              # Registro de alterações do projeto
├── CONTRIBUTING.md           # Guia de contribuição e política estrita de dados sintéticos
├── LICENSE                   # Licença MIT
└── SECURITY.md               # Política de segurança e conformidade LGPD
```

---

## Próximos Passos

- [ ] Priorizar os requisitos (RF01–RF22 e RNF01–RNF12) para a prova de conceito (MVP).
- [ ] Montar a matriz de cenários com dados fictícios/anonimizados para simular contas hospitalares.
- [ ] Levantar com a auditora a lista inicial de regras fatais e não fatais.
- [ ] Pesquisar a estrutura de exportação do Tasy por versão e o padrão XML TISS vigente.
- [ ] Avaliar HL7 FHIR para documentos clínicos de suporte e referências de interoperabilidade.
- [ ] Definir questões arquiteturais em aberto (hospedagem da plataforma, SLA de pagamento e dados clínicos mínimos).
