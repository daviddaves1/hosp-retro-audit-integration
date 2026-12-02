"""Despacho do worker por tabela (refatoração: Replace Conditional with Polymorphism)."""

from hospaudit.domain.enums import JobKind
from hospaudit.queue.worker import HANDLERS


def test_todo_tipo_de_job_tem_tratador():
    """Antes era um if/elif com um else inalcançável; agora um tipo novo sem tratador quebra este teste."""
    assert set(HANDLERS) == set(JobKind)
