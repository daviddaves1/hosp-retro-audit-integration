"""Carga idempotente de catálogo inicial (regras, contratos, prestadores) a partir de um JSON.

Uso: ``python -m hospaudit.seed infra/seed/catalogo-inicial.json``

As regras do catálogo de exemplo vieram das verificações observadas na conta real analisada no
levantamento de requisitos. Elas precisam ser validadas com a auditoria da operadora antes de uso real.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import GlosaType, RulePrecedence, RuleScope, Severity
from hospaudit.domain.models import Contract, Hospital, Rule
from hospaudit.rules_engine.governance import ensure_human_review
from hospaudit.rules_engine.kinds import KINDS
from hospaudit.security import audit_trail

SEED_ACTOR = "seed"


def load(session: Session, data: dict[str, Any]) -> dict[str, int]:
    counts = {"contracts": 0, "hospitals": 0, "rules": 0}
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
    return counts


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
    data = json.loads(_catalog_path(args[0]).read_text(encoding="utf-8"))
    with get_sessionmaker()() as session, session.begin():
        counts = load(session, data)
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
