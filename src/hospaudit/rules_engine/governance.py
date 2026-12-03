"""Trava de governança das regras de auditoria (ADR-003, proposta de IA, seção 1).

A auditoria é retrospectiva: erro administrativo objetivo (soma divergente, guia vencida) pode virar
glosa automática (``FATAL`` → ``AUTO_FATAL``). Glosa ``ASSISTENCIAL`` envolve julgamento clínico e
precisa sempre do aval do auditor, então uma regra assistencial nunca pode ser ``FATAL``.

Vale para todo caminho que cria regra: a API do gestor (criação e nova versão) e a carga do catálogo.
"""

from __future__ import annotations

from hospaudit.domain.enums import GlosaType, Severity

ASSISTENCIAL_FATAL_MESSAGE = (
    "regra ASSISTENCIAL não pode ser FATAL: glosa assistencial exige a validação do auditor (NON_FATAL)"
)


def ensure_human_review(severity: Severity, glosa_type: GlosaType) -> None:
    """Recusa a combinação ``ASSISTENCIAL`` + ``FATAL`` (glosa automática sem auditor)."""
    if glosa_type is GlosaType.ASSISTENCIAL and severity is Severity.FATAL:
        raise ValueError(ASSISTENCIAL_FATAL_MESSAGE)
