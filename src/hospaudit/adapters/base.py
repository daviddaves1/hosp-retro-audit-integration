"""Porta de entrada para sistemas hospitalares (arquitetura hexagonal — RNF08).

Cada sistema/versão tem seu adaptador, que traduz o formato de exportação do hospital para o
modelo canônico. O núcleo da auditoria só conhece ``AccountIn`` e nunca depende do Tasy, do MV etc.
"""

from __future__ import annotations

from typing import Any, Protocol

from hospaudit.ingestion.schemas import AccountIn


class AdapterError(ValueError):
    """Formato de origem inválido; a mensagem é segura para devolver ao hospital."""


class HospitalSystemAdapter(Protocol):
    system: str
    versions: tuple[str, ...]

    def to_canonical(self, payload: dict[str, Any], version: str) -> AccountIn: ...


_REGISTRY: dict[str, HospitalSystemAdapter] = {}


def register(adapter: HospitalSystemAdapter) -> HospitalSystemAdapter:
    _REGISTRY[adapter.system] = adapter
    return adapter


def get_adapter(system: str) -> HospitalSystemAdapter:
    try:
        return _REGISTRY[system]
    except KeyError as exc:
        raise AdapterError(f"sistema hospitalar sem adaptador: {system}") from exc


def available() -> dict[str, tuple[str, ...]]:
    return {name: adapter.versions for name, adapter in sorted(_REGISTRY.items())}
