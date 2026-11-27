"""Trilha de auditoria imutável e encadeada por HMAC-SHA256 (RNF06).

Cada registro guarda o hash do anterior. Alterar ou apagar uma linha (o banco já bloqueia via
trigger) quebraria a cadeia, e ``verify_chain`` aponta exatamente onde.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.models import AuditLogEntry
from hospaudit.security.auth import Principal

GENESIS = "0" * 64
_LOCK_KEY = 0x4155444954  # "AUDIT": serializa inserções para manter a cadeia linear


def _canonical(entry: dict[str, Any]) -> bytes:
    return json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str).encode()


def compute_hash(
    *,
    prev_hash: str,
    at: datetime,
    actor: str,
    actor_roles: list[str],
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict[str, Any],
) -> str:
    body = {
        "prev": prev_hash,
        "at": at.astimezone(UTC).isoformat(),
        "actor": actor,
        "roles": actor_roles,
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "details": details,
    }
    key = get_settings().key_bytes("audit_chain_key")
    return hmac.new(key, _canonical(body), hashlib.sha256).hexdigest()


SYSTEM_ACTOR = "system:hospaudit"


def record(
    session: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: Any,
    details: dict[str, Any] | None = None,
    principal: Principal | None = None,
) -> AuditLogEntry:
    """Grava um evento na mesma transação da operação de negócio."""
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": _LOCK_KEY})
    prev = session.scalar(select(AuditLogEntry.hash).order_by(AuditLogEntry.id.desc()).limit(1)) or GENESIS
    at = datetime.now(UTC).replace(microsecond=0)
    actor = principal.actor if principal else SYSTEM_ACTOR
    roles = principal.role_names if principal else ["SYSTEM"]
    clean_details = json.loads(_canonical(details or {}))
    entry = AuditLogEntry(
        at=at,
        actor=actor,
        actor_roles=roles,
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id),
        details=clean_details,
        prev_hash=prev,
        hash=compute_hash(
            prev_hash=prev,
            at=at,
            actor=actor,
            actor_roles=roles,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=clean_details,
        ),
    )
    session.add(entry)
    session.flush()
    return entry


@dataclass
class ChainVerification:
    valid: bool
    entries_checked: int
    first_invalid_id: int | None = None


def verify_chain(session: Session, batch_size: int = 1000) -> ChainVerification:
    prev = GENESIS
    checked = 0
    last_id = 0
    while True:
        rows = session.scalars(
            select(AuditLogEntry)
            .where(AuditLogEntry.id > last_id)
            .order_by(AuditLogEntry.id)
            .limit(batch_size)
            .execution_options(populate_existing=True)  # sempre o que está no banco
        ).all()
        if not rows:
            return ChainVerification(valid=True, entries_checked=checked)
        for row in rows:
            expected = compute_hash(
                prev_hash=prev,
                at=row.at,
                actor=row.actor,
                actor_roles=list(row.actor_roles),
                action=row.action,
                entity_type=row.entity_type,
                entity_id=row.entity_id,
                details=dict(row.details),
            )
            if row.prev_hash != prev or row.hash != expected:
                return ChainVerification(valid=False, entries_checked=checked, first_invalid_id=row.id)
            prev = row.hash
            checked += 1
            last_id = row.id
