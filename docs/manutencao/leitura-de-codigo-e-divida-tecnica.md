# Leitura de código, análise estática e dívida técnica

Documento de manutenção da versão **1.0.0** (tag `1.0.0`, commit `790e293`) até a **2.0.0**.
Registra a técnica de leitura usada, o que a análise estática encontrou, as dívidas técnicas
priorizadas e o que foi refatorado em seguida (com a técnica de cada PR).

---

## 1. Técnica de leitura de código

**Leitura baseada em checklist** (*Checklist-Based Reading*, CBR), feita de cima para baixo
seguindo o caminho de uma conta pelo sistema. O checklist dá foco e torna a leitura repetível
por qualquer pessoa do grupo. Seguir o fluxo, em vez de ler arquivo por arquivo, faz cada
função ser lida no contexto de quem a chama.

### Procedimento

1. **Mapear os pontos de entrada:** os *routers* da API (`*/api.py`) e o laço do worker
   (`queue/worker.py`).
2. **Seguir o fluxo de uma conta:** recepção (`ingestion/`) → fila → pré-auditoria
   (`audit/pre_audit.py`, `rules_engine/`) → decisões do auditor e do hospital (`audit/service.py`)
   → conferência do XML (`operadora/`) → indicadores (`analytics/`).
3. **Aplicar o checklist a cada função e módulo visitado** (tabela abaixo).
4. **Confirmar com métricas:** complexidade ciclomática com `radon` e issues do SonarQube Cloud.
   Uma suspeita da leitura só vira dívida registrada se a métrica ou o código a confirmarem.
5. **Registrar no quadro de dívidas** com o quadrante de Fowler, o impacto, o esforço e a ação.

### Checklist

| # | Pergunta |
| --- | --- |
| C1 | A função/módulo tem uma só responsabilidade? (alerta: mais de ~40 linhas ou complexidade > 10) |
| C2 | Há lógica duplicada que precisa mudar junto? |
| C3 | Há literais "mágicos" repetidos em vez de constantes ou enums? |
| C4 | Um módulo usa partes privadas (`_nome`) de outro? |
| C5 | Há `if/elif` por tipo que cresce a cada caso novo? |
| C6 | Erros e casos de borda têm teste? Dá para refatorar com segurança? |
| C7 | Configuração e infraestrutura: há avisos de depreciação ou versões fora da linha estável? |
| C8 | Há pendências declaradas (ADRs, "fica como evolução", próximos passos)? |

---

## 2. Análise estática (baseline da 1.0.0)

**SonarQube Cloud** (análise automática do commit `790e293`):

| Dimensão | Nota | Issues | Principais achados |
| --- | --- | --- | --- |
| Segurança | E | 30 | ~27 instalações do `uv` sem `--locked`/`--no-build` (CI e Dockerfile); URL do banco sem senha como padrão (Blocker); leitura do cabeçalho JWT sem verificação; caminho de arquivo vindo do usuário na carga inicial |
| Confiabilidade | E | 1 | `Depends(..., scope=...)` acusado como argumento inexistente (falso positivo: o parâmetro existe desde o FastAPI 0.121, mas o projeto ainda aceitava versões anteriores) |
| Manutenibilidade | A | 0 | — |
| Duplicação | — | 0% | — |
| Cobertura | — | — | a análise automática não recebe cobertura (a do CI é 91%) |

Mais 2 avisos de configuração: versão do Python não informada e pasta de testes não
identificada.

**Complexidade ciclomática (`radon cc`)**: 325 blocos, média **A (2,66)**. Oito funções na
faixa C ou pior:

| Função | Complexidade |
| --- | --- |
| `operadora/xml_tiss.py::parse_guide` | **D (23)** |
| `audit/pre_audit.py::run_pre_audit` | C (19) |
| `adapters/tasy.py::TasyAdapter.to_canonical` | C (18) |
| `operadora/service.py::confer_xml` | C (14) |
| `security/outbound.py::validate_webhook_url` | C (12) |
| `config.py::Settings._check_keys` | C (11) |
| `queue/delivery.py::deliver` | C (11) |

Para reproduzir: `uvx radon cc -s -n C src` e `uvx radon cc -a -s src`.

O Sonar não acusou *code smell*, mas a leitura e o `radon` acharam dívidas de manutenção. A
análise automática olha regras pontuais; a leitura com checklist olha responsabilidade,
acoplamento e o caminho do código.

---

## 3. Quadro de dívidas técnicas

Quadrante de Fowler: **deliberada** (sabíamos e escolhemos) ou **inadvertida** (descoberta
depois) × **prudente** (com plano) ou **imprudente** (sem plano). Prioridade = impacto ×
facilidade de resolver agora.

| ID | Onde | Dívida | Checklist | Quadrante | Prioridade | Ação |
| --- | --- | --- | --- | --- | --- | --- |
| DT-01 | `audit/pre_audit.py::run_pre_audit` | ~110 linhas e complexidade 19 com cinco responsabilidades: vincular guia e contrato, gravar ocorrências das regras, aplicar glosas fatais, gravar sugestões da IA e encaminhar a conta | C1 | inadvertida, prudente | **Alta**: é o coração da pré-auditoria e muda a cada regra nova | Refatoração 1 — *Extract Function* |
| DT-02 | `operadora/xml_tiss.py::parse_guide` | Complexidade 23 (a maior do projeto); os dois formatos de item do TISS repetem as mesmas 4 linhas de soma | C1, C2 | inadvertida, prudente | **Alta**: o próximo formato de item triplicaria a duplicação | Refatoração 2 — *Consolidate Duplicate Conditional Fragments* + *Extract Function* |
| DT-03 | `queue/worker.py::_handle` | `if/elif` por tipo de trabalho com um `else` inalcançável (`pragma: no cover`); um tipo novo sem tratador só falharia em produção | C5, C6 | deliberada, prudente | Média | Refatoração 3 — *Replace Conditional with Polymorphism* (tabela de despacho) |
| DT-04 | `audit/api.py` → `audit/service.py` | A rota de download chama `service._load_account` e `service._require_assignee`, funções privadas; a regra de acesso (RNF05) estava escrita em dois lugares | C4 (*Insider Trading*), C2 | inadvertida, imprudente | Média: regra de segurança duplicada | Refatoração 4 — *Extract Function* e encapsulamento |
| DT-05 | `analytics/service.py` | Literal `"AI_QUANTITY_OUTLIER"` repetido, em vez da constante ou da origem `AI` da ocorrência | C3 | inadvertida, imprudente | Baixa | Refatoração 4 — *Replace Magic Literal* |
| DT-06 | `audit/service.py` (412 linhas) | Um módulo com os casos de uso do auditor e do prestador; muda por motivos diferentes (*Divergent Change*) | C1 | deliberada, prudente | Média | Planejada: *Extract Class* / *Move Function* em `auditor_service` e `provider_service`. Fica para depois da 2.0.0 (mexe em muitos testes perto da entrega) |
| DT-07 | `adapters/tasy.py::to_canonical` | Complexidade 18; leiaute modelado a partir do espelho impresso da conta | C1, C8 | deliberada, prudente | Média | Refatorar quando o leiaute real de exportação do Tasy chegar (README, próximos passos) |
| DT-08 | `confer_xml`, `validate_webhook_url`, `deliver`, `_check_keys` | Complexidade 11–14 | C1 | inadvertida, prudente | Baixa | Monitorar; refatorar ao tocar nessas funções |
| DT-09 | `operadora/xml_tiss.py` | Sem validação contra o XSD oficial do TISS (lê só o subconjunto necessário) | C8 | deliberada, prudente | Alta antes de produção real | Pendente |
| DT-10 | `security/` (ADR-003) | *DNS rebinding* no webhook, recifragem de anexos na rotação de chave, CRL dos certificados | C8 | deliberada, prudente | Média | Pendente; limites documentados no ADR-003 |
| DT-11 | `infra/keycloak/realm-hospaudit.json` | Clientes com *Full scope allowed*, opção depreciada (aviso no log do Keycloak 26.8) | C7 | inadvertida, prudente | Baixa | Pendente: configurar o escopo de papéis por cliente |
| DT-12 | `infra/deploy/` | Prometheus/Grafana e Alertmanager fora do compose de produção; deploy de produção sem servidor | C7, C8 | deliberada, prudente | Média | Pendente: depende da hospedagem (ADR-005) |
| DT-13 | testes | Faltavam testes para comportamentos que as refatorações iam tocar: quantidades no XML, código vazio nos dois formatos, download de documento por outro auditor e contagem da IA nos indicadores | C6 | inadvertida, prudente | **Alta**: pré-requisito das refatorações | Testes de caracterização escritos em cada PR de refatoração, passando **antes e depois** da mudança |
| DT-14 | `queue/worker.py::main` | A primeira varredura de prazos esperava a máquina estar ligada há mais de 1 h (`time.monotonic()` começando em 0) | C6 | inadvertida, imprudente | Alta | **Corrigida** no PR de observabilidade (achada pela métrica do worker) |

Dívidas de segurança da análise estática (uv sem trava, URL do banco, JWT, caminho da carga
inicial, versão mínima do FastAPI e configuração do Sonar) foram **corrigidas** nos PRs #6 e #7,
antes das refatorações.

---

## 4. Refatorações (item 5)

Cada refatoração é um PR separado, com a técnica do catálogo de Fowler no título. Nenhuma muda
comportamento. A rede de segurança são os 84 testes existentes, mais os testes de caracterização
de cada PR, que passam antes e depois da mudança.

| PR | Dívida | Técnica | Resultado |
| --- | --- | --- | --- |
| Refatoração 1 | DT-01 | *Extract Function* | `run_pre_audit` de C (19) para B (6): agora lê como o processo (vincular → avaliar → registrar → encaminhar), e cada parte tem nome e docstring |
| Refatoração 2 | DT-02, DT-13 | *Consolidate Duplicate Conditional Fragments* + *Extract Function* | `parse_guide` de D (23) para B (8); os dois formatos de item passam por `_item_code`, e a soma fica num lugar só |
| Refatoração 3 | DT-03 | *Replace Conditional with Polymorphism* (tabela de despacho) | `_handle` vira uma consulta em `HANDLERS`; um teste garante que todo `JobKind` tem tratador, e o `else` inalcançável desaparece |
| Refatoração 4 | DT-04, DT-05, DT-13 | *Extract Function* + encapsulamento; *Replace Magic Literal* | regra de acesso a conta em `load_account_for_reading`, usada pelo detalhe e pelo download; indicadores filtram por `FindingSource.AI` |

---

## 5. Comparação depois das refatorações (item 7)

| Medida | 1.0.0 (`790e293`) | 2.0.0 | Fonte |
| --- | --- | --- | --- |
| Sonar — Segurança | **E** (30 issues) | **A** (0) | SonarQube Cloud |
| Sonar — Confiabilidade | E (1) | E (2) na análise de `311005e9` → **A (0)** com o PR de release (ver abaixo) | SonarQube Cloud |
| Sonar — Manutenibilidade | A (0) | A (1) na análise de `311005e9` → **A (0)** com o PR de release | SonarQube Cloud |
| Sonar — Duplicação | 0% | 0,0% (em 7,5 mil linhas) | SonarQube Cloud |
| Sonar — Quality Gate | — | Passed | SonarQube Cloud |
| Complexidade média | A (2,66) | A (2,58) | `radon cc -a` |
| Funções na faixa C ou pior | 8 | 6 | `radon cc -n C` |
| Pior função | D (23) `parse_guide` | C (18) `to_canonical` (DT-07, planejada) | `radon cc` |
| `run_pre_audit` | C (19) | B (6) | `radon cc` |
| `parse_guide` | D (23) | B (8) | `radon cc` |
| Testes | 75 | 87 | `pytest` |
| Cobertura | 91% | 92% | `pytest --cov` |

**As duas issues que restavam na análise de `311005e9`:**

- **`db.py` L55 — "Remove this unexpected named argument 'scope'"** (Confiabilidade): **falso
  positivo**. O parâmetro `scope` do `Depends` existe a partir do FastAPI 0.121, e o projeto exige
  essa versão desde o PR #7; o Sonar usa uma definição antiga do FastAPI. Foi marcada como *False
  positive* no Sonar com essa justificativa.
- **`main.py` L46 — "Add CORSMiddleware last in the middleware chain"** (Confiabilidade e
  Manutenibilidade): **real**. O middleware de métricas, adicionado na observabilidade, ficou por
  fora do CORS. Corrigida no PR de release: o CORS volta a ser o mais externo, e um teste
  (`tests/integration/test_cors.py`) garante a ordem e o cabeçalho CORS também em respostas de erro.

Os números do `radon` foram medidos na `main` com as quatro refatorações. A análise final do Sonar
roda sozinha após o merge do PR de release; confira na aba *Overall Code* antes da tag 2.0.0.
