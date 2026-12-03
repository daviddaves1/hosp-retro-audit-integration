"""Máquina de estados da conta hospitalar."""

from __future__ import annotations

from hospaudit.domain.enums import AccountStatus as S

ALLOWED_TRANSITIONS: dict[S, frozenset[S]] = {
    S.RECEIVED: frozenset({S.REJECTED, S.PENDING_REVIEW, S.AWAITING_PROVIDER, S.FINALIZED}),
    S.REJECTED: frozenset(),
    S.PENDING_REVIEW: frozenset({S.AWAITING_PROVIDER, S.FINALIZED}),
    S.AWAITING_PROVIDER: frozenset({S.CONTESTED, S.FINALIZED}),
    S.CONTESTED: frozenset({S.AWAITING_PROVIDER, S.FINALIZED}),
    S.FINALIZED: frozenset({S.XML_CONFERRED, S.XML_DIVERGENT}),
    S.XML_DIVERGENT: frozenset({S.XML_CONFERRED, S.XML_DIVERGENT}),
    S.XML_CONFERRED: frozenset({S.PAID, S.XML_DIVERGENT, S.XML_CONFERRED}),
    S.PAID: frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: S, target: S) -> None:
        super().__init__(f"transição inválida: {current} → {target}")
        self.current = current
        self.target = target


def ensure_transition(current: S, target: S) -> None:
    if target not in ALLOWED_TRANSITIONS[current]:
        raise InvalidTransition(current, target)
