# Evolução da IA na Pré-Auditoria (Cenário Cardiovascular)

**Projeto:** HospAudit — Integração Hospital × Auditoria Retrospectiva  
**Branch de referência:** `feat/backend-pre-auditoria`

---

## 1. Esclarecimento Central: Onde a IA Atua e Governança da Auditoria

Alinhado ao **RNF11** e à natureza retrospectiva do fluxo:

- Como a auditoria é **retrospectiva** (ocorre **após a alta** do paciente), o impacto das verificações estritamente administrativas/contratuais é financeiro (com direito a contestação pelo hospital antes do XML):
  - **Contas limpas** (sem ocorrências) seguem direto para `FINALIZED`, sem sobrecarregar o auditor.
  - **Regras administrativas puramente objetivas** (`Severity.FATAL`, ex.: soma divergente, guia vencida) permanecem com glosa automática (`AUTO_FATAL`).
  - **Toda ocorrência `ASSISTENCIAL` e toda sugestão da IA (`origin=AI`)** passam obrigatoriamente pela análise e aval do auditor humano.
- A IA **não** cria nem decide a glosa sozinha, e **não** atua apenas "depois da glosa pronta" como papel principal.
- A IA atua na etapa de **pré-auditoria** sobre a conta hospitalar recebida, **antes** de o auditor humano abrir a conta, gerando **ocorrências (`Finding`)** com origem `AI`.
- Essas ocorrências chegam na fila do auditor como alertas explicáveis com evidência numérica/clínica e sugestão de valor a glosar.
- O auditor revisa todos os apontamentos pendentes (regras não fatais, ocorrências assistenciais e sugestões da IA) e decide explicitamente:
  - **`CONFIRM`** → transforma a sugestão em Glosa (com eventual ajuste de valor);
  - **`DISMISS`** → descarta com justificativa (evitando que o auditor tenha que reabrir a conta ou caçar itens manualmente linha por linha).

> **Garantia no código (`src/hospaudit/rules_engine/api.py`):**  
> Hoje as regras assistenciais do catálogo inicial já são `NON_FATAL`, mas a API ainda não impede que alguém cadastre uma regra `ASSISTENCIAL` com `severity=FATAL`. Basta adicionar uma validação simples em `RuleBody._check` recusando `glosa_type == ASSISTENCIAL` com `severity == FATAL` (sem alterar o `pre_audit.py`).

Além disso, como evolução complementar (*analytics* / prevenção de retrabalho), a IA também pode aprender com o histórico de decisões humanas (`CONFIRM` vs. `DISMISS` e contestações revertidas) para calibrar alertas futuros e reduzir casos em que o auditor precisa voltar atrás.

---

## 2. Ponto de Partida Atual no Repositório

O projeto já possui a porta de extensão pronta para isso:

- **`src/hospaudit/rules_engine/anomaly.py`**
  - Protocolo: `AnomalyDetector.suggest(session, ctx) -> list[Hit]`
  - Implementação atual: `QuantityOutlierDetector` (compara apenas quantidade individual de `MATERIAL`/`MEDICAMENTO` contra mediana e p95 históricos do mesmo `main_procedure_code`).
- **`src/hospaudit/domain/models.py`**
  - `Account` já possui: `main_procedure_code`, `cid_code`, `admission_at`, `discharge_at`, `care_type`, `accommodation`.
  - `AccountItem` já possui: `category` (`MEDICAMENTO`, `MATERIAL`, `OPME`, `TAXA`, `DIARIA`, `HONORARIO`), `code`, `description`, `performed_on`, `sector`, `quantity`, `unit`, `unit_price`, `total`.

> **Requisito LGPD (RNF03/RNF04) e Explicabilidade (RNF11):** tudo deve continuar rodando **100% local** (sem envio de dados clínicos/sensíveis para APIs externas) e toda sugestão deve trazer sua justificativa clara.

---

## 3. O Que Implementar — As 3 Frentes

### Frente 1 — Detecção de Redundância Terapêutica ("vários quando bastava 1")
**Problema:** o auditor perde tempo identificando e removendo múltiplos medicamentos de mesma finalidade/classe terapêutica cobrados juntos quando bastaria 1.

**Como implementar:**
1. Criar um catálogo estruturado de classes terapêuticas / princípios ativos (ex.: tabela `drug_catalog` ou seed versionado em JSON/PostgreSQL) mapeando código TUSS/BRASÍNDICE/SIMPRO → princípio ativo, classe ATC/terapêutica, via de administração e dose padrão.
2. Criar o detector `TherapeuticRedundancyDetector` (implementando `AnomalyDetector`):
   - Agrupar os itens de `MEDICAMENTO` da conta por `(classe terapêutica, data performed_on e/ou janela de fase clínica)`.
   - Quando houver `>= 2` fármacos distintos da mesma classe terapêutica redundante (ex.: dois inibidores de bomba de prótons, dois antiarrítmicos da mesma subclasse, múltiplos anticoagulantes sobrepostos no mesmo dia sem transição justificada):
     - Gerar um `Hit` explicável listando os itens conflitantes, as datas, os setores e o valor excedente potencial (soma dos redundantes).
     - Evitar falsos positivos com exceções parametrizáveis (ex.: terapia combinada protocolar em UTI ou transição de via IV → VO).

### Frente 2 — Análise de Custo-Efetividade / Substituição ("R\$ 5.000 vs. R\$ 650")
**Problema:** cobrança de medicamento de altíssimo custo (ex.: R\$ 5.000,00) quando existe alternativa terapêutica equivalente na mesma indicação/protocolo por R\$ 650,00.

**Como implementar:**
1. Estender o catálogo terapêutico com:
   - Grupo de equivalência clínica (`equivalence_group_id`) para o procedimento/CID (ou protocolo cardiovascular);
   - Preço de referência histórico (mediana paga em contas finalizadas do mesmo procedimento) e custo da alternativa padrão de primeira linha.
2. Criar o detector `CostEffectivenessDetector`:
   - Comparar cada medicamento/OPME da conta com o grupo de equivalência usado historicamente no mesmo `main_procedure_code` + `cid_code`.
   - Disparar alerta quando:
     - `unit_price` ou `total` exceder significativamente (ex.: `>= 2x` ou acima do p90) o fármaco padrão equivalente usado na maioria das contas finalizadas sem intercorrência; **e**
     - Houver alternativa cadastrada com economia relevante (ex.: diferença absoluta `>= R$ 300,00` ou percentual `>= 50%`).
   - Exemplo de mensagem explicável:
     > *"Sugestão da IA: Item X (R\$ 5.000,00) possui alternativa equivalente Y (custo médio R\$ 650,00) utilizada em 88% das contas de `<procedimento>`. Diferença potencial: R\$ 4.350,00. Verificar justificativa clínica na evolução/prescrição."*
   - Sugestão de glosa parcial no `Hit`: valor da diferença (R\$ 4.350,00) ou flag para análise do auditor.

### Frente 3 — Análise do Cenário Cardiovascular por Fases (Outliers e Discrepâncias)
**Problema:** em procedimentos cardiovasculares existem 3 fases bem definidas, e podem ocorrer outliers, discrepâncias de quantidade/custo ou itens que fogem muito do padrão esperado para cada fase:
1. **Pré-operatório:** preparo para a cirurgia;
2. **Intraoperatório:** durante a cirurgia (anestesia, anticoagulação/heparina, protamina, vasoativos, OPMEs/stents/válvulas, sala cirúrgica);
3. **Pós-operatório:** UTI / enfermaria, controle hemodinâmico, analgesia, antibioticoprofilaxia, recuperação.

**Como implementar:**
1. **Enriquecimento do modelo de entrada (retrocompatível):**
   - Adicionar campo opcional `performed_at` (`datetime` com hora) e/ou `clinical_phase` (`PRE_OP`, `INTRA_OP`, `POST_OP`) nos schemas de ingestão e no adaptador Tasy (`adapters/tasy.py`), mantendo compatibilidade quando vier só a data.
   - Criar classificador heurístico de fase (`infer_clinical_phase`) quando `clinical_phase` não vier explícita, usando `sector` (ex.: `"Centro Cirúrgico"`, `"Hemodinâmica"`, `"Sala Operatória"` → `INTRA_OP`; `"UTI"` / dias após cirurgia → `POST_OP`; internação antes da data cirúrgica → `PRE_OP`) + data/hora relativa ao procedimento principal.
2. **Baseline clínico-estatístico por procedimento:**
   - Construir a partir de contas históricas finalizadas (e/ou protocolos cardiovasculares para os códigos TUSS e CIDs `I00–I99`): distribuição de itens esperados por fase, faixa normal (mediana, IQR/MAD, p95) de quantidade e valor por fase, e tempo esperado de permanência em UTI vs. enfermaria.
3. **Detecção multivariada local + explicabilidade:**
   - Complementar o filtro univariado com um detector multivariado local (ex.: `scikit-learn` com `IsolationForest` ou `LocalOutlierFactor`, ou score robusto baseado em z-score modificado / MAD + frequência condicional $P(\text{item} \mid \text{procedimento}, \text{fase})$):
     - Custo total por fase e proporção sobre a conta;
     - Quantidade de medicamentos por classe em cada fase;
     - Presença de medicamento típico de outra fase (ex.: anestésico geral de centro cirúrgico cobrado em enfermaria pós-op);
     - Discrepância de valor/quantidade em relação a contas do mesmo `main_procedure_code` + `cid_code` + faixa de permanência;
     - Divergência entre duração da cirurgia/internação e consumo de gases, anestésicos ou diárias.
   - **Explicabilidade obrigatória (RNF11):** todo score de anomalia precisa ser decomposto em fatores legíveis (contribuição por feature ou comparação direta com a mediana/percentil do grupo histórico).

---

## 4. Arquitetura Proposta no Código Existente

1. **Composição de detectores (Padrão *Composite*):**
   - Manter a assinatura `AnomalyDetector.suggest(session, ctx) -> list[Hit]`.
   - Criar `CompositeAnomalyDetector` em `src/hospaudit/rules_engine/anomaly.py` orquestrando:
     1. `QuantityOutlierDetector` (`AI_QUANTITY_OUTLIER`)
     2. `TherapeuticRedundancyDetector` (`AI_THERAPEUTIC_REDUNDANCY`)
     3. `CostEffectivenessDetector` (`AI_COST_ALTERNATIVE`)
     4. `CardiovascularPhaseOutlierDetector` (`AI_CARDIO_PHASE_OUTLIER`)
2. **Ciclo de aprendizado contínuo (Retroalimentação):**
   - Usar `findings.status` (`CONFIRMED` / `DISMISSED`) e o desfecho das contestações (`MAINTAIN` / `REVERSE`) para calcular a taxa de acerto por detector no módulo `analytics/` e calibrar limiares.
   - Adicionar detector preventivo de "risco de reversão" antes do `complete-review` para itens com histórico alto de contestação revertida.
3. **Persistência e Migrações:**
   - Nova migração Alembic (`0004_...`) para `performed_at` e `clinical_phase` em `account_items` e tabelas/seed de catálogo farmacológico.
4. **Trava de Governança Assistencial (`src/hospaudit/rules_engine/api.py`):**
   - Manter `src/hospaudit/audit/pre_audit.py` como está (contas limpas vão direto para `FINALIZED` e regras administrativas `FATAL` seguem com `AUTO_FATAL`).
   - Em `RuleBody._check`, bloquear a criação/versionamento de regras com `glosa_type == ASSISTENCIAL` e `severity == FATAL`, garantindo formalmente que toda ocorrência assistencial e toda sugestão da IA (`origin=AI`) exijam aval humano.

---

## 5. Plano Incremental de Desenvolvimento e Validação

- **Etapa 1 — Dados sintéticos e cenário cardiovascular (LGPD):** criar em `tests/fixtures/` contas sintéticas cardiovasculares (ex.: revascularização do miocárdio / implante de stent / troca valvar, CIDs `I20–I25`, `I35`) com itens em Pré, Intra e Pós-operatório e casos injetados (redundância, item de R\$ 5.000,00 vs. equivalente de R\$ 650,00, anestésico no pós-op, outlier de quantidade/custo).
- **Etapa 2 — Catálogo e Frentes 1 e 2:** implementar catálogo de classes terapêuticas e equivalências em `infra/seed/`, implementar `TherapeuticRedundancyDetector` e `CostEffectivenessDetector`, e cobrir com testes em `tests/unit/` e `tests/integration/`.
- **Etapa 3 — Segmentação por fase + Detector Cardiovascular (Frente 3):** implementar `infer_clinical_phase` e estatística/modelo local por fase com explicabilidade.
- **Etapa 4 — Avaliação no TCC / Pesquisa (PICO e Analytics):** medir no módulo `analytics/` a taxa de aceitação das sugestões da IA (`CONFIRMED / total`), redução do tempo de análise, redução de reversões pós-revisão e economia potencial identificada antes do XML TISS.
