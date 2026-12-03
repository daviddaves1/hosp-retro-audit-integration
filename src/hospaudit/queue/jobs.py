"""Fila de trabalhos persistida no PostgreSQL (RF22 / RNF10).

O job é gravado na MESMA transação da operação de negócio (outbox transacional): se a conta foi
aceita, o processamento dela não se perde mesmo que o worker, a rede ou um sistema externo caia.
Workers concorrentes usam ``FOR UPDATE SKIP LOCKED``; falhas são refeitas com backoff exponencial
e, esgotadas as tentativas, o job vai para ``DEAD`` para tratamento manual.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.enums import JobKind, JobStatus
from hospaudit.domain.models import Job

MAX_BACKOFF = timedelta(hours=1)


class SafeJobError(Exception):
    """Erro cuja mensagem foi escrita por nós e não contém dado da conta: pode ir para ``last_error``."""


def enqueue(
    session: Session,
    kind: JobKind,
    payload: dict[str, Any],
    *,
    dedup_key: str | None = None,
    run_after: datetime | None = None,
) -> None:
    stmt = insert(Job).values(
        kind=kind,
        payload=payload,
        dedup_key=dedup_key,
        status=JobStatus.PENDING,
        attempts=0,
        max_attempts=get_settings().job_max_attempts,
        run_after=run_after or datetime.now(UTC),
    )
    if dedup_key:
        stmt = stmt.on_conflict_do_nothing(index_elements=[Job.dedup_key])
    session.execute(stmt)


def claim(session: Session, limit: int = 10) -> list[Job]:
    """Reserva jobs prontos (ou com trava expirada de um worker que morreu)."""
    now = datetime.now(UTC)
    lock_until = now + timedelta(seconds=get_settings().job_lock_seconds)
    ready = (
        select(Job.id)
        .where(
            Job.run_after <= now,
            (Job.status == JobStatus.PENDING)
            | ((Job.status == JobStatus.RUNNING) & (Job.locked_until < now)),
        )
        .order_by(Job.run_after, Job.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    stmt = (
        update(Job)
        .where(Job.id.in_(ready.scalar_subquery()))
        .values(status=JobStatus.RUNNING, locked_until=lock_until, attempts=Job.attempts + 1)
        .returning(Job)
        .execution_options(synchronize_session=False)
    )
    return list(session.scalars(stmt).all())


def _owned(job_id: int, attempts: int) -> ColumnElement[bool]:
    """Só quem reservou ESTA tentativa pode concluí-la (se a trava expirou e outro worker
    reservou de novo, ``attempts`` mudou e a atualização tardia não tem efeito)."""
    return (Job.id == job_id) & (Job.attempts == attempts) & (Job.status == JobStatus.RUNNING)


def complete(session: Session, job_id: int, attempts: int) -> bool:
    result = session.execute(
        update(Job)
        .where(_owned(job_id, attempts))
        .values(status=JobStatus.DONE, locked_until=None, last_error=None)
        .returning(Job.id)
    )
    return result.scalar_one_or_none() is not None


def backoff_for(attempts: int) -> timedelta:
    base = get_settings().job_backoff_base_seconds
    return min(timedelta(seconds=base * (2 ** max(attempts - 1, 0))), MAX_BACKOFF)


def fail(session: Session, job: Job, error: str) -> JobStatus:
    status = JobStatus.DEAD if job.attempts >= job.max_attempts else JobStatus.PENDING
    session.execute(
        update(Job)
        .where(_owned(job.id, job.attempts))
        .values(
            status=status,
            locked_until=None,
            last_error=error[:2000],
            run_after=datetime.now(UTC) + backoff_for(job.attempts),
        )
    )
    return status


def retry_dead(session: Session, job_id: int) -> bool:
    result = session.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == JobStatus.DEAD)
        .values(status=JobStatus.PENDING, attempts=0, run_after=datetime.now(UTC), last_error=None)
        .returning(Job.id)
    )
    return result.scalar_one_or_none() is not None
