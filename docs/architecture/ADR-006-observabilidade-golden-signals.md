# ADR-006 — Observabilidade pelos Golden Signals (Prometheus + Grafana)

- **Status:** aceita
- **Data:** 2026-12-01

## Contexto

O hospital envia a conta fechada e espera a resposta da API; a pré-auditoria roda depois, no
worker, a partir de uma fila no PostgreSQL ([ADR-002](ADR-002-fila-no-postgresql.md)). Uma conta
que demora para chegar à fila do auditor atrasa o faturamento, e o objetivo do projeto é justamente
reduzir o tempo entre o fechamento da conta e o pagamento. Logs mostram eventos isolados, mas não
respondem perguntas como "a integração está mais lenta que ontem?" ou "o worker está dando conta?".

O livro de SRE do Google propõe quatro sinais de ouro (*Golden Signals*) para monitorar um serviço
voltado ao usuário: **latência, tráfego, erros e saturação**. Se só for possível medir quatro
coisas, devem ser essas.

## Decisão

Instrumentar a API e o worker com `prometheus-client`, coletar com **Prometheus** e exibir no
**Grafana** um painel provisionado como código (`infra/observability/`).

| Sinal | Métrica | Por que importa aqui |
| --- | --- | --- |
| **Latência** | `hospaudit_http_request_duration_seconds` (histograma por método e rota). Painel: p50/p95/p99 e p95 por rota | O sistema do hospital fica esperando a resposta do `POST /api/v1/accounts`. Medimos o p95, e não a média, porque a média esconde as requisições lentas que travam a integração |
| **Tráfego** | `hospaudit_http_requests_total` (por método, rota e status) e `hospaudit_worker_jobs_total` | Mostra o volume de contas recebidas e de pré-auditorias feitas. Tráfego zerado em horário comercial é sinal de integração quebrada do lado do hospital |
| **Erros** | Mesmo contador, filtrado por `status=~"5.."`. Pelo lado do worker: `outcome` igual a `retry`, `dead` ou `lost_lock` | 5xx é falha nossa. 4xx (token, mTLS, validação) é recusa correta e aparece separado no painel "Respostas por status", para não esconder nem inflar a taxa de erro |
| **Saturação** | `hospaudit_queue_oldest_ready_seconds` (há quanto tempo o trabalho pronto mais antigo espera) e `hospaudit_queue_jobs{status}` | Antes de faltar CPU, o que satura primeiro é o worker. Quando ele não acompanha a chegada de contas, a espera cresce. É o sinal que antecipa o atraso no faturamento |

**Métrica principal escolhida para o trabalho:** a **latência p95 do envio de contas**
(`POST /api/v1/accounts`), acompanhada da **espera do trabalho mais antigo na fila**. As duas
juntas medem o caminho que o projeto quer encurtar: a conta chegar e ficar pronta para o auditor.
A primeira mostra o que o hospital sente; a segunda mostra quanto tempo a conta espera, depois de
aceita, até a pré-auditoria.

Alertas iniciais (`infra/observability/alertas.yml`, visíveis em `localhost:9090/alerts`):

| Alerta | Condição | Sinal |
| --- | --- | --- |
| LatenciaAltaRecepcaoDeContas | p95 do envio de contas acima de 1 s por 5 min | latência |
| TaxaDeErrosAlta | 5xx acima de 2% das respostas por 5 min | erros |
| TrafegoParado | nenhuma conta em 30 min, das 8h às 18h (Brasília) | tráfego |
| FilaAtrasada | trabalho pronto esperando mais de 5 min | saturação |
| TrabalhosMortos | algum trabalho na fila morta | saturação/erros |
| AlvoForaDoAr | API ou worker sem responder à coleta | disponibilidade |

### Decisões de implementação

- **Rótulo pelo template da rota** (`/api/v1/provider/accounts/{account_id}`), nunca o caminho
  real: o número de séries fica limitado e nenhum id de conta ou dado do paciente aparece nas
  métricas (LGPD).
- **Modo multiprocesso:** a API roda com `uvicorn --workers 2`. Com `PROMETHEUS_MULTIPROC_DIR`
  (definido no Dockerfile, em `/tmp`, que é tmpfs), os contadores de cada processo são somados na
  coleta. Sem isso, cada coleta cairia num processo diferente e os números iriam e voltariam.
- **Saturação lida do banco na hora da coleta:** a fila é uma tabela, então o tamanho e a idade
  vêm de uma consulta simples, sempre consistentes entre processos. Se o banco cair, a coleta
  continua e `hospaudit_queue_scrape_ok` vai a 0.
- **`/metrics` fora da internet:** o gateway nginx só encaminha rotas da lista (as demais
  respondem 404) e o worker expõe a porta 9101 apenas na rede interna. Prometheus e Grafana
  publicam porta só em `127.0.0.1`, e o Grafana exige login (senha gerada no `infra/.env`).
- **Painel como código:** fonte de dados e painel são provisionados por arquivo e o painel não
  aceita edição pela interface. Mudar o painel é mudar o JSON no repositório, com PR e revisão.
- **Verificado no pipeline:** a etapa "Subida da aplicação" do CI confere que o Prometheus coleta
  a API e o worker, que as métricas do envio de contas e da pré-auditoria aparecem e que o painel
  está provisionado no Grafana.

## Consequências

- A primeira varredura de prazos do worker passou a acontecer logo no início. Antes ela esperava
  o tempo de atividade da máquina passar do intervalo (1 h), o que atrasava a primeira varredura
  em runners e VMs recém-ligados. O problema foi descoberto pela métrica do worker.
- Os limites dos alertas são um ponto de partida; com dados reais de produção viram SLOs
  (por exemplo, "99% dos envios de conta abaixo de 1 s no mês").
- Em produção, falta adicionar Prometheus e Grafana ao `docker-compose.prod.yml` (ou usar um
  serviço gerenciado) e um Alertmanager para enviar os alertas por e-mail ou chat.
