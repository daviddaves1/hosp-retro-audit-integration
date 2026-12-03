"""Catálogo farmacológico em memória para os detectores da IA (S2-IA).

Só os códigos da conta e as alternativas do mesmo grupo de equivalência são lidos do banco: um
catálogo real (Brasíndice/SIMPRO) tem dezenas de milhares de itens.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from hospaudit.domain.enums import ClinicalPhase
from hospaudit.domain.models import DrugCatalogEntry


@dataclass(frozen=True)
class DrugInfo:
    code: str
    name: str
    active_ingredient: str
    therapeutic_class: str
    equivalence_group: str | None = None
    reference_price: Decimal | None = None
    route: str | None = None
    expected_phases: frozenset[ClinicalPhase] = frozenset()
    combination_allowed: bool = False

    @classmethod
    def from_entry(cls, entry: DrugCatalogEntry) -> DrugInfo:
        return cls(
            code=entry.code,
            name=entry.name,
            active_ingredient=entry.active_ingredient,
            therapeutic_class=entry.therapeutic_class,
            equivalence_group=entry.equivalence_group,
            reference_price=entry.reference_price,
            route=entry.route,
            expected_phases=frozenset(ClinicalPhase(p) for p in entry.expected_phases),
            combination_allowed=entry.combination_allowed,
        )


class DrugCatalog:
    def __init__(self, drugs: Iterable[DrugInfo]) -> None:
        self._by_code = {d.code: d for d in drugs}

    def get(self, code: str) -> DrugInfo | None:
        return self._by_code.get(code)

    def equivalents(self, drug: DrugInfo) -> list[DrugInfo]:
        """Outros itens do mesmo grupo de equivalência (alternativas), em ordem de código."""
        if drug.equivalence_group is None:
            return []
        return sorted(
            (
                d
                for d in self._by_code.values()
                if d.equivalence_group == drug.equivalence_group and d != drug
            ),
            key=lambda d: d.code,
        )

    @classmethod
    def load(cls, session: Session, codes: Iterable[str]) -> DrugCatalog:
        wanted = sorted(set(codes))
        if not wanted:
            return cls([])
        groups = select(DrugCatalogEntry.equivalence_group).where(
            DrugCatalogEntry.code.in_(wanted), DrugCatalogEntry.equivalence_group.is_not(None)
        )
        entries = session.scalars(
            select(DrugCatalogEntry).where(
                or_(DrugCatalogEntry.code.in_(wanted), DrugCatalogEntry.equivalence_group.in_(groups))
            )
        )
        return cls(DrugInfo.from_entry(e) for e in entries)
