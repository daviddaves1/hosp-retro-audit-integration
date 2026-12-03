"""Regressões dos achados da revisão independente de segurança e lógica de negócio."""

from __future__ import annotations

import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import select, update

from hospaudit.audit import service
from hospaudit.audit.schemas import FindingDecisionIn
from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import JobKind, Role
from hospaudit.domain.models import Glosa, Job
from hospaudit.errors import Conflict
from hospaudit.queue import jobs
from hospaudit.security.auth import Principal
from tests.fixtures.contas import AUTHORIZATION_A, HOSPITAL_A, account_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration


def _claimed_account(client, actors, external_id="CONTA-R1", **overrides):
    payload = account_payload(external_id, **overrides)
    account_id = client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a).json()["account_id"]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    return account_id, client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()


def test_glosa_total_nunca_passa_do_valor_da_conta(client, actors, platform):
    expired = {**AUTHORIZATION_A, "valid_until": "2026-10-01"}
    assert (
        client.put("/api/v1/operadora/authorizations", json=expired, headers=actors.operadora).status_code
        == 200
    )
    _, detail = _claimed_account(client, actors)
    main_glosa = sum(
        Decimal(g["amount"])
        for g in detail["glosas"]
        if g["item_id"] is None
        or next(i for i in detail["items"] if i["id"] == g["item_id"])["counts_in_total"]
    )
    assert main_glosa == Decimal(detail["total_billed"])  # guia vencida consome tudo; nada passa do total
    assert {"GUIA_VENCIDA"} <= {g["rule_code"] for g in detail["glosas"]}


def test_decisoes_concorrentes_na_mesma_ocorrencia(client, actors, platform):
    _, detail = _claimed_account(client, actors, "CONTA-R2")
    finding_id = next(f["id"] for f in detail["findings"] if f["rule_code"] == "ITEM_DUPLICADO")
    principal = Principal(subject="s", actor="auditor1", roles=frozenset({Role.AUDITOR}))
    body = FindingDecisionIn(decision="CONFIRM", note="Confirmado após conferência do relatório.")
    results: dict[str, object] = {}

    def first() -> None:
        with get_sessionmaker()() as s, s.begin():
            service.decide_finding(s, principal, finding_id, body)
            time.sleep(0.5)  # segura a trava da conta
        results["first"] = "ok"

    def second() -> None:
        time.sleep(0.1)
        try:
            with get_sessionmaker()() as s, s.begin():
                service.decide_finding(s, principal, finding_id, body)
            results["second"] = "ok"
        except Conflict as exc:
            results["second"] = exc

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert results["first"] == "ok"
    assert isinstance(results["second"], Conflict)
    with get_sessionmaker()() as s:
        assert len(s.scalars(select(Glosa).where(Glosa.finding_id == finding_id)).all()) == 1


def test_xml_de_conta_com_glosa_da_conta_inteira_pode_ser_conferido(client, actors, platform):
    expired = {**AUTHORIZATION_A, "valid_until": "2026-10-01"}
    client.put("/api/v1/operadora/authorizations", json=expired, headers=actors.operadora)
    account_id, detail = _claimed_account(client, actors, "CONTA-R3")
    for f in detail["findings"]:
        if f["status"] == "OPEN":
            client.post(
                f"/api/v1/audit/findings/{f['id']}/decision",
                json={"decision": "DISMISS", "note": "Sem efeito: a guia está vencida."},
                headers=actors.auditor,
            )
    client.post(f"/api/v1/audit/accounts/{account_id}/complete-review", headers=actors.auditor)
    view = client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()
    for g in view["glosas"]:
        client.post(f"/api/v1/provider/glosas/{g['id']}/accept", headers=actors.hospital_a)
    result = client.get(f"/api/v1/provider/accounts/{account_id}/result", headers=actors.hospital_a).json()
    assert Decimal(result["total_approved"]) == 0
    xml = (
        "<mensagemTISS><numeroGuiaPrestador>G-TESTE-0001</numeroGuiaPrestador>"
        f"<codigoPrestadorNaOperadora>{HOSPITAL_A}</codigoPrestadorNaOperadora>"
        "<valorTotal><valorTotalGeral>0.00</valorTotalGeral></valorTotal></mensagemTISS>"
    ).encode()
    r = client.post(
        "/api/v1/operadora/xml-conference",
        content=xml,
        headers={**actors.operadora, "Content-Type": "application/xml"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["result"] == "OK"


def test_nova_versao_preserva_a_anterior_para_contas_antigas(client, actors, platform):
    rules = client.get("/api/v1/rules", headers=actors.gestor).json()
    high = next(r for r in rules if r["code"] == "ALTO_CUSTO_JUSTIFICATIVA")
    body = {
        "name": "Alto custo (limite novo)",
        "kind": "HIGH_COST_ITEM",
        "params": {"min_unit_price": "500"},
        "severity": "NON_FATAL",
        "glosa_type": "ASSISTENCIAL",
        "valid_from": "2026-11-01",
    }
    assert (
        client.post(f"/api/v1/rules/{high['id']}/versions", json=body, headers=actors.gestor).status_code
        == 201
    )
    versions = {
        r["version"]: r
        for r in client.get("/api/v1/rules", headers=actors.gestor).json()
        if r["code"] == "ALTO_CUSTO_JUSTIFICATIVA"
    }
    assert versions[1]["valid_to"] == "2026-10-31" and versions[1]["active"] is True
    # Conta fechada em 23/10 (antes da v2), processada agora: ainda vale a v1 (limite 150)
    _, detail = _claimed_account(client, actors, "CONTA-R4")
    high_cost = [f for f in detail["findings"] if f["rule_code"] == "ALTO_CUSTO_JUSTIFICATIVA"]
    assert len(high_cost) == 1 and high_cost[0]["rule_version"] == 1


def test_worker_que_perdeu_a_trava_nao_conclui_o_job(db):
    with get_sessionmaker()() as s, s.begin():
        jobs.enqueue(s, JobKind.DEADLINE_SCAN, {}, dedup_key="lock-test")
    with get_sessionmaker()() as s, s.begin():
        (job,) = jobs.claim(s, 1)
        stale_attempts = job.attempts
        job_id = job.id
    with get_sessionmaker()() as s, s.begin():  # trava expira e outro worker reserva
        s.execute(
            update(Job).where(Job.id == job_id).values(locked_until=datetime.now(UTC) - timedelta(seconds=1))
        )
    with get_sessionmaker()() as s, s.begin():
        assert jobs.claim(s, 1)[0].attempts == stale_attempts + 1
    with get_sessionmaker()() as s, s.begin():
        assert jobs.complete(s, job_id, stale_attempts) is False


def test_auditor_so_ve_alertas_da_fila_livre_e_das_suas_contas(client, actors, platform):
    from datetime import date

    from hospaudit.queue.deadlines import scan

    account_id, _ = _claimed_account(client, actors, "CONTA-R5")  # atribuída ao auditor1
    with get_sessionmaker()() as s, s.begin():
        scan(s, today=date(2026, 11, 21))
    assert [a["account_id"] for a in client.get("/api/v1/audit/alerts", headers=actors.auditor).json()] == [
        account_id
    ]
    assert client.get("/api/v1/audit/alerts", headers=actors.auditor2).json() == []
    assert len(client.get("/api/v1/audit/alerts", headers=actors.gestor).json()) == 1


# S1-BE-04: glosa assistencial sempre passa pelo auditor --------------------------------------
_ASSISTENCIAL_FATAL = {
    "name": "Alto custo como glosa automática",
    "kind": "HIGH_COST_ITEM",
    "params": {"min_unit_price": "500"},
    "severity": "FATAL",
    "glosa_type": "ASSISTENCIAL",
    "valid_from": "2026-11-01",
}


def test_regra_assistencial_nao_pode_ser_fatal_na_criacao(client, actors, platform):
    body = {**_ASSISTENCIAL_FATAL, "code": "ASSISTENCIAL_AUTOMATICA", "scope": "NATIONAL"}
    r = client.post("/api/v1/rules", json=body, headers=actors.gestor)
    assert r.status_code == 422, r.text
    assert r.headers["content-type"].startswith("application/problem+json")
    assert "ASSISTENCIAL não pode ser FATAL" in r.text
    codes = {x["code"] for x in client.get("/api/v1/rules?active_only=false", headers=actors.gestor).json()}
    assert "ASSISTENCIAL_AUTOMATICA" not in codes
    # Regra administrativa objetiva continua podendo ser FATAL (glosa automática, AUTO_FATAL)
    ok = {**body, "code": "ADMINISTRATIVA_AUTOMATICA", "glosa_type": "ADMINISTRATIVA"}
    assert client.post("/api/v1/rules", json=ok, headers=actors.gestor).status_code == 201


def test_regra_assistencial_nao_vira_fatal_em_nova_versao(client, actors, platform):
    rules = client.get("/api/v1/rules", headers=actors.gestor).json()
    high = next(r for r in rules if r["code"] == "ALTO_CUSTO_JUSTIFICATIVA")
    r = client.post(f"/api/v1/rules/{high['id']}/versions", json=_ASSISTENCIAL_FATAL, headers=actors.gestor)
    assert r.status_code == 422, r.text
    versions = [
        x
        for x in client.get("/api/v1/rules?active_only=false", headers=actors.gestor).json()
        if x["code"] == "ALTO_CUSTO_JUSTIFICATIVA"
    ]
    # Nada mudou: segue só a v1, ativa, NON_FATAL e sem fim de vigência
    assert [(v["version"], v["active"], v["severity"], v["valid_to"]) for v in versions] == [
        (1, True, "NON_FATAL", None)
    ]


def test_catalogo_com_regra_assistencial_fatal_e_recusado_inteiro(session):
    from hospaudit.domain.models import Rule
    from hospaudit.seed import load

    catalog = {
        "rules": [
            {**_ASSISTENCIAL_FATAL, "code": "ADMIN_OK", "glosa_type": "ADMINISTRATIVA", "scope": "NATIONAL"},
            {**_ASSISTENCIAL_FATAL, "code": "ASSIST_FATAL", "scope": "NATIONAL"},
        ]
    }
    with pytest.raises(ValueError, match="ASSISTENCIAL não pode ser FATAL"):
        load(session, catalog)
    # Validação antes de gravar: nem a regra válida que vinha antes entrou
    assert session.scalars(select(Rule.code)).all() == []
