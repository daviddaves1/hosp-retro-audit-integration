"""Fase da cirurgia de cada item (pré, intra ou pós-operatório) para a IA da pré-auditoria (S2-IA).

O relatório "Conta paciente" do Tasy traz setor e data em cada material e medicamento, não a hora.
Por isso a inferência usa principalmente o setor e a data comparada com a do procedimento principal:

- fase enviada na conta → vale a enviada;
- setor cirúrgico (Centro cirúrgico, Hemodinâmica...) ou honorário do procedimento principal → intra;
- setor de internação/UTI → pré se antes do dia do procedimento, pós se depois; no mesmo dia, só com
  a hora (``performed_at``) dos dois lados; sem ela a fase fica desconhecida (não se inventa).

Quais setores são cirúrgicos ou de internação é dado (tabela ``sector_phases``, carregada pelo seed),
não código: outro hospital ou especialidade entra só com dados novos.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.domain.enums import ClinicalPhase, ItemCategory, SectorKind
from hospaudit.domain.models import Account, AccountItem, SectorPhase


def normalize(text: str) -> str:
    """Minúsculas, sem acento e só letras/dígitos separados por um espaço."""
    decomposed = unicodedata.normalize("NFKD", text)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c)).lower()
    return " ".join(re.findall(r"[a-z0-9]+", plain))


@dataclass(frozen=True)
class SectorMap:
    """Reconhece o tipo de setor por trecho do nome (palavras inteiras, o trecho mais longo vence)."""

    entries: tuple[tuple[re.Pattern[str], SectorKind], ...]

    @classmethod
    def from_rows(cls, rows: Iterable[tuple[str, SectorKind]]) -> SectorMap:
        normalized = sorted(((normalize(p), k) for p, k in rows if normalize(p)), key=lambda r: -len(r[0]))
        return cls(tuple((re.compile(rf"\b{re.escape(p)}\b"), k) for p, k in normalized))

    @classmethod
    def load(cls, session: Session) -> SectorMap:
        rows = session.execute(select(SectorPhase.pattern, SectorPhase.kind))
        return cls.from_rows((pattern, kind) for pattern, kind in rows)

    def classify(self, sector: str | None) -> SectorKind | None:
        if not sector:
            return None
        text = normalize(sector)
        return next((kind for pattern, kind in self.entries if pattern.search(text)), None)


@dataclass(frozen=True)
class PhaseContext:
    """Referência temporal da cirurgia de uma conta, para classificar cada item."""

    sectors: SectorMap
    main_procedure_code: str
    procedure_day: date | None
    procedure_at: datetime | None

    def is_main_procedure_fee(self, item: AccountItem) -> bool:
        return item.category is ItemCategory.HONORARIO and item.code == self.main_procedure_code

    def infer(self, item: AccountItem) -> ClinicalPhase | None:
        return infer_clinical_phase(item, self)


def procedure_moment(
    account: Account, items: Sequence[AccountItem], sectors: SectorMap
) -> tuple[date | None, datetime | None]:
    """Dia (e hora, se houver) do procedimento principal.

    O dia vem do honorário do procedimento principal; sem ele, do primeiro dia com item em setor
    cirúrgico. A hora é a mais cedo entre esses itens naquele dia, quando o sistema mandou a hora.
    """
    fees = [
        i for i in items if i.category is ItemCategory.HONORARIO and i.code == account.main_procedure_code
    ]
    surgical = [i for i in items if sectors.classify(i.sector) is SectorKind.SURGICAL]
    anchors = fees or surgical
    if not anchors:
        return None, None
    day = min(i.performed_on for i in anchors)
    times = [i.performed_at for i in (*fees, *surgical) if i.performed_on == day and i.performed_at]
    return day, min(times) if times else None


def infer_clinical_phase(item: AccountItem, ctx: PhaseContext) -> ClinicalPhase | None:
    if item.clinical_phase is not None:
        return item.clinical_phase
    kind = ctx.sectors.classify(item.sector)
    if kind is SectorKind.SURGICAL or ctx.is_main_procedure_fee(item):
        return ClinicalPhase.INTRA_OP
    if kind is not SectorKind.WARD or ctx.procedure_day is None:
        return None
    if item.performed_on < ctx.procedure_day:
        return ClinicalPhase.PRE_OP
    if item.performed_on > ctx.procedure_day:
        return ClinicalPhase.POST_OP
    if item.performed_at and ctx.procedure_at:
        return ClinicalPhase.PRE_OP if item.performed_at < ctx.procedure_at else ClinicalPhase.POST_OP
    return None


def phase_context(session: Session, account: Account, items: Sequence[AccountItem]) -> PhaseContext:
    sectors = SectorMap.load(session)
    day, at = procedure_moment(account, items, sectors)
    return PhaseContext(sectors, account.main_procedure_code, day, at)


def assign_clinical_phases(session: Session, account: Account, items: Sequence[AccountItem]) -> PhaseContext:
    """Grava a fase inferida nos itens que chegaram sem ela (a fase enviada nunca é trocada)."""
    ctx = phase_context(session, account, items)
    for item in items:
        if item.clinical_phase is None:
            item.clinical_phase = infer_clinical_phase(item, ctx)
    return ctx
