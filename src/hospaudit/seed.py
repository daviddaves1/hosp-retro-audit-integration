"""Carga idempotente de catálogo inicial (regras, contratos, prestadores) a partir de um JSON.

Uso: ``python -m hospaudit.seed infra/seed/catalogo-inicial.json``

O catálogo pode incluir outros arquivos da MESMA pasta (``"includes": ["catalogo-farmacologico.json"]``),
para separar regras, catálogo farmacológico e setores sem mudar o comando do seed nos composes.
Regras são versionadas (a carga só cria a versão 1). Medicamentos e setores são dado de referência:
a carga atualiza o que mudou.

As regras do catálogo de exemplo vieram das verificações observadas na conta real analisada no
levantamento de requisitos. Elas precisam ser validadas com a auditoria da operadora antes de uso real.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import ClinicalPhase, GlosaType, RulePrecedence, RuleScope, SectorKind, Severity
from hospaudit.domain.models import Contract, DrugCatalogEntry, Hospital, Rule, SectorPhase
from hospaudit.rules_engine.clinical_phase import normalize
from hospaudit.rules_engine.governance import ensure_human_review
from hospaudit.rules_engine.kinds import KINDS
from hospaudit.security import audit_trail

SEED_ACTOR = "seed"
_LIST_KEYS = ("contracts", "hospitals", "rules", "drugs", "sector_phases")
_INCLUDE_NAME = r"^[0-9A-Za-z._-]{1,80}\.json$"

GroupCode = Annotated[str, StringConstraints(pattern=r"^[A-Z][A-Z0-9_]{1,79}$")]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class DrugIn(BaseModel):
    """Entrada do catálogo farmacológico. Formato genérico: serve para qualquer medicamento ou OPME."""

    model_config = ConfigDict(extra="forbid")

    code: Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z.\-]{1,20}$")]
    name: Name
    active_ingredient: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]
    therapeutic_class: GroupCode
    equivalence_group: GroupCode | None = None
    reference_price: Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=4)] | None = None
    route: Annotated[str, StringConstraints(max_length=20)] | None = None
    expected_phases: list[ClinicalPhase] = Field(default_factory=list)
    combination_allowed: bool = False


class SectorPhaseIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    kind: SectorKind


def _load_drugs(session: Session, raw: list[dict[str, Any]]) -> int:
    drugs = [DrugIn.model_validate(d) for d in raw]  # valida tudo antes de gravar
    changed = 0
    for d in drugs:
        values = d.model_dump(mode="json", exclude={"code"})
        values["reference_price"] = d.reference_price
        entry = session.get(DrugCatalogEntry, d.code)
        if entry is None:
            session.add(DrugCatalogEntry(code=d.code, **values))
            changed += 1
        elif any(getattr(entry, k) != v for k, v in values.items()):
            for k, v in values.items():
                setattr(entry, k, v)
            changed += 1
    return changed


def _load_sector_phases(session: Session, raw: list[dict[str, Any]]) -> int:
    sectors = [SectorPhaseIn.model_validate(s) for s in raw]
    changed = 0
    for s in sectors:
        pattern = normalize(s.pattern)
        entry = session.get(SectorPhase, pattern)
        if entry is None:
            session.add(SectorPhase(pattern=pattern, kind=s.kind))
            changed += 1
        elif entry.kind is not s.kind:
            entry.kind = s.kind
            changed += 1
    return changed


def load(session: Session, data: dict[str, Any]) -> dict[str, int]:
    counts = {"contracts": 0, "hospitals": 0, "rules": 0, "drugs": 0, "sector_phases": 0}
    for c in data.get("contracts", []):
        if session.scalar(select(Contract.id).where(Contract.code == c["code"])) is None:
            session.add(
                Contract(
                    code=c["code"],
                    name=c["name"],
                    precedence=RulePrecedence(c.get("precedence", "OPERATOR_FIRST")),
                    payment_deadline_days=c.get("payment_deadline_days", 30),
                )
            )
            counts["contracts"] += 1
    for h in data.get("hospitals", []):
        if session.scalar(select(Hospital.id).where(Hospital.code == h["code"])) is None:
            session.add(Hospital(code=h["code"], name=h["name"]))
            counts["hospitals"] += 1
    session.flush()
    rules = data.get("rules", [])
    # Valida o catálogo inteiro antes de gravar qualquer regra (a carga não passa pela API).
    for r in rules:
        ensure_human_review(Severity(r["severity"]), GlosaType(r["glosa_type"]))
    for r in rules:
        scope = RuleScope(r["scope"])
        if session.scalar(select(Rule.id).where(Rule.code == r["code"], Rule.scope == scope)) is not None:
            continue
        kind = KINDS[r["kind"]]
        rule = Rule(
            code=r["code"],
            version=1,
            name=r["name"],
            description=r.get("description"),
            kind=r["kind"],
            params=kind.parse_params(r.get("params", {})).model_dump(mode="json"),
            severity=Severity(r["severity"]),
            glosa_type=GlosaType(r["glosa_type"]),
            scope=scope,
            valid_from=date.fromisoformat(r.get("valid_from", "2026-01-01")),
            active=True,
            created_by=SEED_ACTOR,
        )
        session.add(rule)
        session.flush()
        audit_trail.record(
            session,
            action="RULE_CREATED",
            entity_type="rule",
            entity_id=rule.id,
            details={"code": rule.code, "version": 1, "scope": scope.value, "seed": True},
        )
        counts["rules"] += 1
    counts["drugs"] = _load_drugs(session, data.get("drugs", []))
    counts["sector_phases"] = _load_sector_phases(session, data.get("sector_phases", []))
    if counts["drugs"] or counts["sector_phases"]:
        session.flush()
        audit_trail.record(
            session,
            action="REFERENCE_CATALOG_LOADED",
            entity_type="catalog",
            entity_id="drug_catalog",
            details={"drugs_changed": counts["drugs"], "sector_phases_changed": counts["sector_phases"]},
        )
    return counts


def read_catalog(path: Path) -> dict[str, Any]:
    """Lê o catálogo e junta as listas dos arquivos de ``includes`` (só da mesma pasta, um nível)."""

    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    for name in data.pop("includes", []):
        if not isinstance(name, str) or not re.fullmatch(_INCLUDE_NAME, name):
            raise SystemExit(f"include inválido no catálogo: {name!r}")
        included_path = _catalog_path(str(path.parent / name))
        if included_path.parent != path.parent:
            raise SystemExit("include fora da pasta do catálogo")
        included = json.loads(included_path.read_text(encoding="utf-8"))
        if "includes" in included:
            raise SystemExit("include não pode ter outros includes")
        for key in _LIST_KEYS:
            data[key] = [*data.get(key, []), *included.get(key, [])]
    return data


def _catalog_path(raw: str) -> Path:
    """Valida o caminho do catálogo informado pelo operador (só arquivo .json existente)."""
    path = Path(raw).resolve()
    if path.suffix.lower() != ".json" or not path.is_file():
        raise SystemExit("o catálogo deve ser um arquivo .json existente")
    return path


def main(argv: list[str] | None = None) -> None:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        raise SystemExit("uso: python -m hospaudit.seed <arquivo.json>")
    data = read_catalog(_catalog_path(args[0]))
    with get_sessionmaker()() as session, session.begin():
        counts = load(session, data)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
