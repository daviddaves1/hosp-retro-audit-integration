"""Seleção das regras aplicáveis (RN04) e avaliação da conta."""

from __future__ import annotations

import logging
from collections import defaultdict
from dataclasses import dataclass
from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from hospaudit.domain.enums import RulePrecedence, RuleScope
from hospaudit.domain.models import Contract, Rule
from hospaudit.rules_engine.kinds import KINDS, EvaluationContext, Hit

logger = logging.getLogger(__name__)


@dataclass
class RuleHit:
    rule: Rule
    hit: Hit


def choose_by_precedence(candidates: list[Rule], contract: Contract | None) -> list[Rule]:
    """Escolhe, para cada código de regra, a versão que vale para o contrato do beneficiário.

    Ordem: regra específica do contrato > (local × nacional conforme ``contract.precedence``).
    Sem contrato identificado, vale a regra da operadora (padrão mais conservador).
    """
    precedence = contract.precedence if contract else RulePrecedence.OPERATOR_FIRST
    if precedence is RulePrecedence.OPERATOR_FIRST:
        order = {RuleScope.CONTRACT: 0, RuleScope.OPERATOR: 1, RuleScope.NATIONAL: 2}
    else:
        order = {RuleScope.CONTRACT: 0, RuleScope.NATIONAL: 1, RuleScope.OPERATOR: 2}
    by_code: dict[str, list[Rule]] = defaultdict(list)
    for rule in candidates:
        if rule.scope is RuleScope.CONTRACT and (contract is None or rule.contract_id != contract.id):
            continue
        by_code[rule.code].append(rule)
    chosen = []
    for rules in by_code.values():
        rules.sort(key=lambda r: (order[r.scope], -r.version))
        chosen.append(rules[0])
    return sorted(chosen, key=lambda r: r.code)


def applicable_rules(session: Session, contract: Contract | None, on: date) -> list[Rule]:
    candidates = session.scalars(
        select(Rule).where(
            Rule.active.is_(True),
            Rule.valid_from <= on,
            or_(Rule.valid_to.is_(None), Rule.valid_to >= on),
        )
    ).all()
    return choose_by_precedence(list(candidates), contract)


def evaluate(ctx: EvaluationContext, rules: list[Rule]) -> list[RuleHit]:
    results: list[RuleHit] = []
    for rule in rules:
        kind = KINDS.get(rule.kind)
        if kind is None:
            logger.error("regra %s v%s com tipo desconhecido: %s", rule.code, rule.version, rule.kind)
            continue
        params = kind.parse_params(rule.params)
        for hit in kind.evaluate(ctx, params):
            if hit.amount > 0:
                results.append(RuleHit(rule, hit))
    return results
