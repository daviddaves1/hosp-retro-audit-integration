"""Cada tipo de regra, testado isoladamente com contas em memória (sem banco)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from hospaudit.domain.enums import ItemCategory, RulePrecedence, RuleScope, Severity
from hospaudit.domain.models import Account, AccountItem, Authorization, Contract, Rule
from hospaudit.rules_engine.engine import choose_by_precedence
from hospaudit.rules_engine.kinds import KINDS, EvaluationContext


def item(seq, category, code, qty="1", unit="10.00", total=None, day=date(2026, 10, 7), **kw) -> AccountItem:
    q, u = Decimal(qty), Decimal(unit)
    return AccountItem(
        id=uuid.uuid4(),
        seq=seq,
        category=category,
        code=code,
        description=f"item {code}",
        performed_on=day,
        quantity=q,
        unit_price=u,
        total=Decimal(total) if total else (q * u).quantize(Decimal("0.01")),
        sector=kw.pop("sector", "CC"),
        counts_in_total=category is not ItemCategory.HONORARIO,
        **kw,
    )


def ctx(
    items, *, auth=None, admission=datetime(2026, 10, 7, 15, tzinfo=UTC), discharge=None, procedure="31102379"
):
    account = Account(
        id=uuid.uuid4(),
        guide_number="G1",
        admission_at=admission,
        discharge_at=discharge or datetime(2026, 10, 8, 12, tzinfo=UTC),
        main_procedure_code=procedure,
        total_billed=sum((i.total for i in items if i.counts_in_total), Decimal("0")),
    )
    return EvaluationContext(account=account, items=items, authorization=auth)


def run(kind: str, context: EvaluationContext, **params):
    k = KINDS[kind]
    return k.evaluate(context, k.parse_params(params))


def test_value_mismatch_glosa_so_o_excedente():
    hits = run("ITEM_VALUE_MISMATCH", ctx([item(1, ItemCategory.MATERIAL, "A", "2", "0.46", "1.92")]))
    assert len(hits) == 1
    assert hits[0].amount == Decimal("1.00")


def test_value_mismatch_ignora_cobranca_a_menor():
    assert run("ITEM_VALUE_MISMATCH", ctx([item(1, ItemCategory.MATERIAL, "A", "2", "1.00", "1.50")])) == []


def test_duplicate_aponta_so_as_repeticoes():
    items = [
        item(1, ItemCategory.MATERIAL, "LUVA", "2", "1.74"),
        item(2, ItemCategory.MATERIAL, "LUVA", "2", "1.74"),
        item(3, ItemCategory.MATERIAL, "LUVA", "2", "1.74", day=date(2026, 10, 8)),
    ]
    hits = run("DUPLICATE_ITEM", ctx(items))
    assert [h.item.seq for h in hits] == [2]
    assert hits[0].amount == Decimal("3.48")


def test_duplicate_respeita_setor_quando_configurado():
    items = [
        item(1, ItemCategory.MATERIAL, "X", sector="CC"),
        item(2, ItemCategory.MATERIAL, "X", sector="UI"),
    ]
    assert run("DUPLICATE_ITEM", ctx(items), same_sector=True) == []
    assert len(run("DUPLICATE_ITEM", ctx(items), same_sector=False)) == 1


def test_room_fees_mantem_a_de_maior_porte():
    items = [
        item(1, ItemCategory.TAXA, "60023120", unit="331.21"),
        item(2, ItemCategory.TAXA, "60023155", unit="583.77"),
    ]
    hits = run("MULTIPLE_ROOM_FEES", ctx(items), codes=["60023120", "60023155"])
    assert len(hits) == 1 and hits[0].item.code == "60023120"
    assert hits[0].amount == Decimal("331.21")


def test_daily_rate_uma_noite_uma_diaria():
    items = [item(1, ItemCategory.DIARIA, "D", "1", "140.52")]
    assert run("DAILY_RATE_VS_STAY", ctx(items)) == []
    items = [item(1, ItemCategory.DIARIA, "D", "3", "140.52")]
    hits = run("DAILY_RATE_VS_STAY", ctx(items))
    assert hits[0].amount == Decimal("281.04")


def test_daily_rate_mesmo_dia_conta_uma_diaria():
    same_day = datetime(2026, 10, 7, 20, tzinfo=UTC)
    items = [item(1, ItemCategory.DIARIA, "D", "1", "100")]
    assert run("DAILY_RATE_VS_STAY", ctx(items, discharge=same_day)) == []


def test_high_cost():
    items = [
        item(1, ItemCategory.MATERIAL, "S", "1", "155.00"),
        item(2, ItemCategory.MATERIAL, "F", "1", "24"),
    ]
    hits = run("HIGH_COST_ITEM", ctx(items), min_unit_price="150")
    assert [h.item.code for h in hits] == ["S"]


def test_max_quantity_por_dia():
    items = [
        item(1, ItemCategory.MEDICAMENTO, "DIP", "3", "0.91"),
        item(2, ItemCategory.MEDICAMENTO, "DIP", "2", "0.91"),
    ]
    hits = run("MAX_QUANTITY", ctx(items), item_code="DIP", max_quantity="4", period="DAY")
    assert len(hits) == 1 and hits[0].amount == Decimal("0.91")


def test_outside_stay():
    items = [item(1, ItemCategory.MATERIAL, "X", day=date(2026, 10, 1)), item(2, ItemCategory.MATERIAL, "Y")]
    hits = run("ITEM_OUTSIDE_STAY", ctx(items))
    assert [h.item.seq for h in hits] == [1]


def _auth(codes, valid_until=date(2026, 10, 31)):
    return Authorization(
        authorized_items=[{"code": c, "quantity": q} for c, q in codes], valid_until=valid_until
    )


def test_not_authorized_sem_guia_aponta_todos_os_procedimentos():
    items = [item(1, ItemCategory.OPME, "57401", unit="1000"), item(2, ItemCategory.MATERIAL, "X")]
    hits = run("ITEM_NOT_AUTHORIZED", ctx(items))
    assert [h.item.seq for h in hits] == [1]


def test_not_authorized_confere_codigo_e_quantidade_por_profissional():
    items = [
        item(1, ItemCategory.HONORARIO, "P1", unit="1000", professional_role="CIRURGIAO"),
        item(2, ItemCategory.HONORARIO, "P1", unit="300", professional_role="AUXILIAR"),
        item(3, ItemCategory.OPME, "K", "2", "500"),
        item(4, ItemCategory.OPME, "Z", "1", "50"),
    ]
    hits = run("ITEM_NOT_AUTHORIZED", ctx(items, auth=_auth([("P1", 1), ("K", 1)])))
    by_seq = {h.item.seq: h.amount for h in hits}
    assert by_seq == {3: Decimal("500.00"), 4: Decimal("50.00")}


def test_guide_expired():
    items = [item(1, ItemCategory.MATERIAL, "X", unit="10")]
    context = ctx(items, auth=_auth([], valid_until=date(2026, 10, 1)))
    hits = run("GUIDE_EXPIRED", context)
    assert len(hits) == 1 and hits[0].item is None and hits[0].amount == Decimal("10.00")
    assert run("GUIDE_EXPIRED", ctx(items, auth=_auth([]))) == []


def test_requires_procedure():
    items = [item(1, ItemCategory.OPME, "57401", unit="1000")]
    assert (
        run("ITEM_REQUIRES_PROCEDURE", ctx(items), item_codes=["57401"], allowed_procedures=["31102379"])
        == []
    )
    hits = run(
        "ITEM_REQUIRES_PROCEDURE",
        ctx(items, procedure="99999999"),
        item_codes=["57401"],
        allowed_procedures=["31102379"],
    )
    assert len(hits) == 1


def test_parametros_desconhecidos_sao_rejeitados():
    with pytest.raises(ValueError, match="Extra inputs"):
        KINDS["HIGH_COST_ITEM"].parse_params({"min_unit_price": 1, "codigo_livre": "os.system"})


# ------------------------------------------------------------------------------ precedência (RN04)
def rule(code, scope, version=1, contract_id=None) -> Rule:
    return Rule(
        id=uuid.uuid4(),
        code=code,
        scope=scope,
        version=version,
        contract_id=contract_id,
        kind="HIGH_COST_ITEM",
        params={},
        severity=Severity.NON_FATAL,
    )


def test_precedencia_local_primeiro():
    contract = Contract(id=uuid.uuid4(), precedence=RulePrecedence.OPERATOR_FIRST)
    chosen = choose_by_precedence([rule("R", RuleScope.NATIONAL), rule("R", RuleScope.OPERATOR)], contract)
    assert [r.scope for r in chosen] == [RuleScope.OPERATOR]


def test_precedencia_nacional_primeiro():
    contract = Contract(id=uuid.uuid4(), precedence=RulePrecedence.NATIONAL_FIRST)
    chosen = choose_by_precedence([rule("R", RuleScope.NATIONAL), rule("R", RuleScope.OPERATOR)], contract)
    assert [r.scope for r in chosen] == [RuleScope.NATIONAL]


def test_regra_do_contrato_vence_e_so_vale_para_ele():
    mine, other = uuid.uuid4(), uuid.uuid4()
    contract = Contract(id=mine, precedence=RulePrecedence.NATIONAL_FIRST)
    rules = [
        rule("R", RuleScope.NATIONAL),
        rule("R", RuleScope.CONTRACT, contract_id=mine),
        rule("S", RuleScope.CONTRACT, contract_id=other),
    ]
    chosen = choose_by_precedence(rules, contract)
    assert [(r.code, r.scope) for r in chosen] == [("R", RuleScope.CONTRACT)]


def test_sem_contrato_vale_regra_da_operadora_e_maior_versao():
    rules = [
        rule("R", RuleScope.NATIONAL),
        rule("R", RuleScope.OPERATOR, 1),
        rule("R", RuleScope.OPERATOR, 2),
    ]
    chosen = choose_by_precedence(rules, None)
    assert chosen[0].scope is RuleScope.OPERATOR and chosen[0].version == 2


def test_datas_comparadas_no_fuso_local():
    """Entrada às 22h30 de Brasília já é o dia seguinte em UTC; itens do dia local são válidos."""
    from datetime import timedelta, timezone

    brt = timezone(timedelta(hours=-3))
    admission = datetime(2026, 10, 7, 22, 30, tzinfo=brt).astimezone(UTC)
    discharge = datetime(2026, 10, 8, 23, 0, tzinfo=brt).astimezone(UTC)
    items = [
        item(1, ItemCategory.MATERIAL, "X", day=date(2026, 10, 7)),
        item(2, ItemCategory.MATERIAL, "Y", day=date(2026, 10, 8)),
    ]
    context = ctx(items, admission=admission, discharge=discharge)
    assert run("ITEM_OUTSIDE_STAY", context) == []
    diarias = [item(1, ItemCategory.DIARIA, "D", "1", "100")]
    assert run("DAILY_RATE_VS_STAY", ctx(diarias, admission=admission, discharge=discharge)) == []
    guia = Authorization(authorized_items=[], valid_until=date(2026, 10, 7))
    assert run("GUIDE_EXPIRED", ctx(items, auth=guia, admission=admission, discharge=discharge)) == []


def test_sessao_da_api_comita_antes_da_resposta():
    from typing import get_args

    from hospaudit.db import DbSession

    depends = get_args(DbSession)[1]
    assert depends.scope == "function"
