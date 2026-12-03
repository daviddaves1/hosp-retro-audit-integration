"""Worker da fila: pré-auditoria, entrega de webhooks e varredura de prazos.

Cada trabalho roda na sua própria transação. Se o processo cair no meio, a trava expira e outro
worker retoma; se um destino externo estiver fora do ar, o trabalho volta com backoff (RF22).
"""

from __future__ import annotations

import logging
import signal
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from types import FrameType
from typing import Any

from prometheus_client import start_http_server
from sqlalchemy.orm import Session

from hospaudit.audit.pre_audit import run_pre_audit
from hospaudit.config import get_settings
from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import JobKind, JobStatus
from hospaudit.domain.models import Job
from hospaudit.logging_config import configure_logging
from hospaudit.observability.metrics import WORKER_JOB_LATENCY, WORKER_JOBS, process_registry
from hospaudit.queue import deadlines, delivery, jobs

logger = logging.getLogger("hospaudit.worker")


JobHandler = Callable[[Session, dict[str, Any]], object]


def _pre_audit(session: Session, payload: dict[str, Any]) -> None:
    run_pre_audit(session, uuid.UUID(payload["account_id"]))


def _deliver_notification(session: Session, payload: dict[str, Any]) -> None:
    delivery.deliver(session, uuid.UUID(payload["notification_id"]))


def _deadline_scan(session: Session, payload: dict[str, Any]) -> None:
    deadlines.scan(session)


# Um tratador por tipo de trabalho. Tipo novo = uma função e uma entrada aqui; o teste
# test_todo_tipo_de_job_tem_tratador garante que nenhum JobKind fica sem tratador.
HANDLERS: dict[JobKind, JobHandler] = {
    JobKind.PRE_AUDIT: _pre_audit,
    JobKind.DELIVER_NOTIFICATION: _deliver_notification,
    JobKind.DEADLINE_SCAN: _deadline_scan,
}


def _handle(session: Session, job: Job) -> None:
    HANDLERS[job.kind](session, job.payload)


class _LostLock(Exception):
    pass


def process_batch(limit: int = 10) -> int:
    """Processa até ``limit`` trabalhos prontos. Retorna quantos foram tentados."""
    maker = get_sessionmaker()
    with maker() as session, session.begin():
        claimed = [
            (j.id, j.kind, dict(j.payload), j.attempts, j.max_attempts) for j in jobs.claim(session, limit)
        ]
    for job_id, kind, payload, attempts, max_attempts in claimed:
        job = Job(id=job_id, kind=kind, payload=payload, attempts=attempts, max_attempts=max_attempts)
        started = time.perf_counter()
        try:
            with maker() as session, session.begin():
                _handle(session, job)
                if not jobs.complete(session, job_id, attempts):
                    raise _LostLock
            WORKER_JOBS.labels(kind.value, "success").inc()
        except _LostLock:
            # Outro worker reservou o job depois que a trava expirou: desfaz tudo o que este fez.
            logger.warning("job %s: trava perdida para outro worker; resultado descartado", job_id)
            WORKER_JOBS.labels(kind.value, "lost_lock").inc()
        except Exception as exc:
            logger.warning(
                "job %s (%s) falhou na tentativa %s: %s", job_id, kind, attempts, type(exc).__name__
            )
            with maker() as session, session.begin():
                # Só o tipo do erro: a mensagem pode conter dados da conta (fica visível em /admin/jobs/dead).
                detail = (
                    f"{type(exc).__name__}: {exc}"
                    if isinstance(exc, jobs.SafeJobError)
                    else type(exc).__name__
                )
                status = jobs.fail(session, job, detail)
            WORKER_JOBS.labels(kind.value, "dead" if status is JobStatus.DEAD else "retry").inc()
            if status is JobStatus.DEAD:
                logger.error("job %s (%s) esgotou as tentativas e foi para DEAD", job_id, kind)
        finally:
            WORKER_JOB_LATENCY.labels(kind.value).observe(time.perf_counter() - started)
    return len(claimed)


def schedule_deadline_scan() -> None:
    interval = get_settings().deadline_scan_interval_seconds
    bucket = int(datetime.now(UTC).timestamp()) // interval
    with get_sessionmaker()() as session, session.begin():
        jobs.enqueue(session, JobKind.DEADLINE_SCAN, {}, dedup_key=f"deadline_scan:{bucket}")


def drain(max_rounds: int = 50) -> int:
    """Processa tudo o que estiver pronto (usado em testes e em execuções pontuais)."""
    total = 0
    for _ in range(max_rounds):
        n = process_batch()
        total += n
        if n == 0:
            break
    return total


class _Stopper:
    stop = False

    def __call__(self, signum: int, frame: FrameType | None) -> None:
        logger.info("sinal %s recebido; encerrando após o lote atual", signum)
        self.stop = True


def main() -> None:
    configure_logging()
    settings = get_settings()
    stopper = _Stopper()
    signal.signal(signal.SIGTERM, stopper)
    signal.signal(signal.SIGINT, stopper)
    if settings.worker_metrics_port:
        # Séries criadas zeradas: o painel mostra 0 (e não "sem dados") antes do primeiro trabalho.
        for job_kind in JobKind:
            WORKER_JOB_LATENCY.labels(job_kind.value)
            for outcome in ("success", "retry", "dead", "lost_lock"):
                WORKER_JOBS.labels(job_kind.value, outcome)
        # Só na rede interna (o compose não publica esta porta); o Prometheus coleta daqui.
        start_http_server(settings.worker_metrics_port, registry=process_registry())
    logger.info("worker iniciado (ambiente=%s)", settings.environment)
    last_scan = float("-inf")  # primeira varredura logo no início (monotonic pode ser < intervalo)
    while not stopper.stop:
        try:
            if time.monotonic() - last_scan > settings.deadline_scan_interval_seconds:
                schedule_deadline_scan()
                last_scan = time.monotonic()
            if process_batch() == 0:
                time.sleep(settings.worker_poll_seconds)
        except Exception:  # banco fora do ar etc.: espera e tenta de novo, sem derrubar o processo
            logger.exception("erro no laço do worker; nova tentativa em 5s")
            time.sleep(5)


if __name__ == "__main__":
    main()
