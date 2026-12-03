"""Métricas Prometheus organizadas pelos quatro Golden Signals (Google SRE).

| Sinal       | Métrica                                                   | Origem      |
| ----------- | --------------------------------------------------------- | ----------- |
| Latência    | ``hospaudit_http_request_duration_seconds`` (histograma)  | API         |
|             | ``hospaudit_worker_job_duration_seconds`` (histograma)    | worker      |
| Tráfego     | ``hospaudit_http_requests_total`` (por rota e status)     | API         |
|             | ``hospaudit_worker_jobs_total`` (por tipo e resultado)    | worker      |
| Erros       | as mesmas, filtrando ``status=~"5.."`` / ``outcome!="success"`` | API e worker |
| Saturação   | ``hospaudit_queue_jobs`` e ``hospaudit_queue_oldest_ready_seconds`` | banco (fila) |

A API roda com vários processos (``uvicorn --workers``). Com ``PROMETHEUS_MULTIPROC_DIR`` definido
(o Dockerfile define), cada processo grava seus contadores em arquivos e a coleta soma todos.
Os rótulos usam o *template* da rota (``/accounts/{account_id}``), nunca o caminho real: ids e dados
de conta não viram séries nem aparecem nas métricas.

``/metrics`` não passa pelo gateway (o nginx responde 404 para qualquer rota fora da lista); só o
Prometheus, na rede interna, alcança a porta da API.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Histogram,
    generate_latest,
    multiprocess,
)
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector
from sqlalchemy import func, select
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from hospaudit.domain.enums import JobStatus
from hospaudit.domain.models import Job

logger = logging.getLogger("hospaudit.metrics")

CONTENT_TYPE = CONTENT_TYPE_LATEST
_MULTIPROC_DIR = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
if _MULTIPROC_DIR:  # o diretório fica em /tmp (tmpfs): vazio a cada início do contêiner
    try:
        os.makedirs(_MULTIPROC_DIR, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(
            f"PROMETHEUS_MULTIPROC_DIR={_MULTIPROC_DIR} precisa ser gravável "
            "(em contêiner só leitura, monte /tmp como tmpfs)"
        ) from exc

# Faixas pensadas para uma API de integração: a maior parte abaixo de 250 ms; acima de 2,5 s é
# lento para o sistema do hospital que está enviando a conta.
_HTTP_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_JOB_BUCKETS = (0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0)

HTTP_REQUESTS = Counter(
    "hospaudit_http_requests",
    "Requisições HTTP atendidas pela API (tráfego e erros).",
    ["method", "route", "status"],
)
HTTP_LATENCY = Histogram(
    "hospaudit_http_request_duration_seconds",
    "Tempo de resposta da API, do recebimento ao fim da resposta (latência).",
    ["method", "route"],
    buckets=_HTTP_BUCKETS,
)
WORKER_JOBS = Counter(
    "hospaudit_worker_jobs",
    "Trabalhos da fila processados pelo worker, por tipo e resultado.",
    ["kind", "outcome"],
)
WORKER_JOB_LATENCY = Histogram(
    "hospaudit_worker_job_duration_seconds",
    "Tempo de processamento de um trabalho da fila (pré-auditoria, webhook, prazos).",
    ["kind"],
    buckets=_JOB_BUCKETS,
)

_UNMATCHED = "<sem-rota>"
_IGNORED_PATHS = frozenset({"/metrics"})


def _route_template(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) else _UNMATCHED


class MetricsMiddleware(BaseHTTPMiddleware):
    """Mede latência, tráfego e erros de toda requisição (inclusive as recusadas antes da rota)."""

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.url.path in _IGNORED_PATHS:
            return await call_next(request)
        start = time.perf_counter()
        status = 500  # se a exceção escapar, conta como erro de servidor
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = _route_template(request)
            HTTP_LATENCY.labels(request.method, route).observe(time.perf_counter() - start)
            HTTP_REQUESTS.labels(request.method, route, str(status)).inc()


class QueueCollector(Collector):
    """Saturação lida do banco no momento da coleta: tamanho da fila e idade do trabalho mais antigo.

    Fica fora do modo multiprocesso de propósito: o valor vem do banco (é o mesmo para todos os
    processos), então é calculado uma vez por coleta, por quem atende o ``/metrics``.
    """

    def collect(self) -> Iterator[GaugeMetricFamily]:
        jobs = GaugeMetricFamily(
            "hospaudit_queue_jobs",
            "Trabalhos na fila por situação (PENDING aguardando, RUNNING em execução, DEAD esgotados).",
            labels=["status"],
        )
        oldest = GaugeMetricFamily(
            "hospaudit_queue_oldest_ready_seconds",
            "Há quantos segundos o trabalho pronto mais antigo espera um worker (0 = fila em dia).",
        )
        up = GaugeMetricFamily(
            "hospaudit_queue_scrape_ok", "1 se a leitura da fila no banco funcionou nesta coleta."
        )
        try:
            counts, age = self._read()
        except Exception:  # banco fora do ar: a métrica de saúde da coleta mostra o problema
            logger.warning("não foi possível ler a fila para as métricas", exc_info=True)
            up.add_metric([], 0)
            yield up
            return
        for status in (JobStatus.PENDING, JobStatus.RUNNING, JobStatus.DEAD):
            jobs.add_metric([status.value], counts.get(status, 0))
        oldest.add_metric([], age)
        up.add_metric([], 1)
        yield jobs
        yield oldest
        yield up

    def _read(self) -> tuple[dict[JobStatus, int], float]:
        from hospaudit.db import get_sessionmaker  # import tardio: coletar não abre conexão no import

        now = datetime.now(UTC)
        with get_sessionmaker()() as session:
            rows = session.execute(
                select(Job.status, func.count())
                .where(Job.status.in_([JobStatus.PENDING, JobStatus.RUNNING, JobStatus.DEAD]))
                .group_by(Job.status)
            ).all()
            first_ready = session.scalar(
                select(func.min(Job.run_after)).where(Job.status == JobStatus.PENDING, Job.run_after <= now)
            )
        counts = {JobStatus(status): int(n) for status, n in rows}
        age = max(0.0, (now - first_ready).total_seconds()) if first_ready else 0.0
        return counts, age


def process_registry() -> CollectorRegistry:
    """Contadores e histogramas deste serviço (somando os processos no modo multiprocesso)."""
    if _MULTIPROC_DIR:
        registry = CollectorRegistry(support_collectors_without_names=True)
        multiprocess.MultiProcessCollector(registry)
        return registry
    return REGISTRY


_queue_registry = CollectorRegistry(auto_describe=False)
_queue_registry.register(QueueCollector())


def render_api_metrics() -> bytes:
    """Texto do ``/metrics`` da API: métricas HTTP + saturação da fila."""
    return generate_latest(process_registry()) + generate_latest(_queue_registry)
