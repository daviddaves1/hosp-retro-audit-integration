"""Contingência (fila, webhook, prazos), gestão de regras versionadas e sugestões da IA."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select, update

from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import AccountStatus, ItemCategory, JobKind, JobStatus
from hospaudit.domain.models import Account, AccountItem, Hospital, Job
from hospaudit.security.outbound import verify_signature
from tests.fixtures.contas import HOSPITAL_A, account_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration


@pytest.fixture
def webhook(monkeypatch, client, actors, platform):
    """Hospital A com webhook; o 'servidor' do hospital é simulado por um MockTransport."""
    received: list[httpx.Request] = []
    state = {"status": 503}

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(state["status"])

    real_client = httpx.Client
    monkeypatch.setattr(
        "hospaudit.queue.delivery.httpx.Client",
        lambda **kw: real_client(transport=httpx.MockTransport(handler), **kw),
    )
    r = client.patch(
        f"/api/v1/admin/hospitals/{HOSPITAL_A}",
        json={"webhook_url": "https://hospital-a.test/hook", "rotate_webhook_secret": True},
        headers=actors.gestor,
    )
    assert r.status_code == 200
    return {"received": received, "state": state, "secret": r.json()["webhook_secret"]}


def _jobs(kind: JobKind) -> list[Job]:
    with get_sessionmaker()() as s:
        return list(s.scalars(select(Job).where(Job.kind == kind)).all())


def _make_ready() -> None:
    with get_sessionmaker()() as s, s.begin():
        s.execute(update(Job).values(run_after=datetime.now(UTC)))


def test_webhook_fora_do_ar_reenvia_ate_entregar(client, actors, webhook):
    payload = account_payload(
        items=[
            {
                "seq": 1,
                "category": "DIARIA",
                "code": "60000635",
                "description": "Diaria",
                "performed_on": "2026-10-07",
                "quantity": "1",
                "unit_price": "140.52",
                "total": "140.52",
            },
        ]
    )
    client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a)
    run_worker()  # pré-auditoria finaliza a conta → notificação → 1ª entrega falha (503)
    job = _jobs(JobKind.DELIVER_NOTIFICATION)[0]
    assert job.status is JobStatus.PENDING and job.attempts == 1 and "503" in job.last_error
    assert len(webhook["received"]) == 1

    webhook["state"]["status"] = 200  # hospital volta
    _make_ready()
    run_worker()
    job = _jobs(JobKind.DELIVER_NOTIFICATION)[0]
    assert job.status is JobStatus.DONE and job.attempts == 2
    request = webhook["received"][-1]
    body = request.content
    assert json.loads(body)["event"] == "ACCOUNT_FINALIZED"
    assert "beneficiary" not in body.decode() and "card" not in body.decode()
    ts = int(request.headers["X-HospAudit-Timestamp"])
    assert verify_signature(webhook["secret"], ts, body, request.headers["X-HospAudit-Signature"])


def test_tentativas_esgotadas_vao_para_dead_e_gestor_reenfileira(client, actors, webhook):
    client.post(
        "/api/v1/accounts",
        json=account_payload(
            items=[
                {
                    "seq": 1,
                    "category": "DIARIA",
                    "code": "60000635",
                    "description": "Diaria",
                    "performed_on": "2026-10-07",
                    "quantity": "1",
                    "unit_price": "140.52",
                    "total": "140.52",
                },
            ]
        ),
        headers=actors.hospital_a,
    )
    run_worker()
    with get_sessionmaker()() as s, s.begin():
        s.execute(
            update(Job).where(Job.kind == JobKind.DELIVER_NOTIFICATION).values(attempts=7, max_attempts=8)
        )
    _make_ready()
    run_worker()
    dead = client.get("/api/v1/admin/jobs/dead", headers=actors.gestor).json()
    assert len(dead) == 1 and dead[0]["kind"] == "DELIVER_NOTIFICATION"
    webhook["state"]["status"] = 204
    assert client.post(f"/api/v1/admin/jobs/{dead[0]['id']}/retry", headers=actors.gestor).status_code == 200
    run_worker()
    assert _jobs(JobKind.DELIVER_NOTIFICATION)[0].status is JobStatus.DONE


def test_falha_na_pre_auditoria_nao_perde_a_conta(client, actors, platform, monkeypatch):
    calls = {"n": 0}
    from hospaudit.queue import worker

    original = worker.run_pre_audit

    def flaky(session, account_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("banco de regras indisponível")
        return original(session, account_id)

    monkeypatch.setattr(worker, "run_pre_audit", flaky)
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    assert (
        client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()["status"]
        == "RECEIVED"
    )
    _make_ready()
    run_worker()
    assert client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()[
        "status"
    ] == ("PENDING_REVIEW")


def test_alerta_de_prazo(client, actors, platform):
    from hospaudit.queue.deadlines import scan

    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()  # prazo = 22/11/2026
    with get_sessionmaker()() as s, s.begin():
        assert scan(s, today=date(2026, 11, 1)) == 0
        assert scan(s, today=date(2026, 11, 20)) == 1
        assert scan(s, today=date(2026, 11, 21)) == 0  # sem duplicar
    alerts = client.get("/api/v1/audit/alerts", headers=actors.auditor).json()
    assert alerts[0]["account_id"] == account_id and "vence em 2 dia(s)" in alerts[0]["message"]


def test_regras_versionadas_e_auditadas(client, actors, platform):
    kinds = client.get("/api/v1/rules/kinds", headers=actors.auditor).json()
    assert {"DUPLICATE_ITEM", "HIGH_COST_ITEM", "ITEM_NOT_AUTHORIZED"} <= {k["kind"] for k in kinds}
    rules = client.get("/api/v1/rules", headers=actors.gestor).json()
    high = next(r for r in rules if r["code"] == "ALTO_CUSTO_JUSTIFICATIVA")

    body = {
        "name": "Alto custo (limite novo)",
        "kind": "HIGH_COST_ITEM",
        "params": {"min_unit_price": "200"},
        "severity": "NON_FATAL",
        "glosa_type": "ASSISTENCIAL",
        "valid_from": "2026-01-01",
    }
    r = client.post(f"/api/v1/rules/{high['id']}/versions", json=body, headers=actors.gestor)
    assert r.status_code == 201 and r.json()["version"] == 2
    active = [
        x for x in client.get("/api/v1/rules", headers=actors.gestor).json() if x["code"] == high["code"]
    ]
    assert [x["version"] for x in active] == [2]
    history = client.get("/api/v1/rules?active_only=false", headers=actors.gestor).json()
    assert sorted(x["version"] for x in history if x["code"] == high["code"]) == [1, 2]

    # Com limite 200 o sensor de R$ 155 não é mais apontado; a ocorrência guarda a versão usada
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    assert "ALTO_CUSTO_JUSTIFICATIVA" not in {f["rule_code"] for f in detail["findings"]}
    assert all(f["rule_version"] is not None for f in detail["findings"])

    # Parâmetros inválidos, tipo desconhecido e duplicidade de código
    bad = client.post(
        "/api/v1/rules",
        json={**body, "code": "NOVA", "scope": "OPERATOR", "params": {"x": 1}},
        headers=actors.gestor,
    )
    assert bad.status_code == 422
    unknown = client.post(
        "/api/v1/rules",
        json={**body, "code": "NOVA", "scope": "OPERATOR", "kind": "EXEC_SQL"},
        headers=actors.gestor,
    )
    assert unknown.status_code == 422
    dup = client.post(
        "/api/v1/rules",
        json={**body, "code": "ALTO_CUSTO_JUSTIFICATIVA", "scope": "OPERATOR"},
        headers=actors.gestor,
    )
    assert dup.status_code == 409
    contract_rule = client.post(
        "/api/v1/rules",
        json={
            **body,
            "code": "ALTO_CUSTO_JUSTIFICATIVA",
            "scope": "CONTRACT",
            "contract_code": "PLANO-DEMO-LOCAL",
            "params": {"min_unit_price": "100"},
        },
        headers=actors.gestor,
    )
    assert contract_rule.status_code == 201
    assert (
        client.post(f"/api/v1/rules/{contract_rule.json()['id']}/deactivate", headers=actors.gestor).json()[
            "active"
        ]
        is False
    )


def _history(n: int, qty: str) -> None:
    """Contas finalizadas do mesmo procedimento para formar o histórico da IA."""
    with get_sessionmaker()() as s, s.begin():
        hospital = s.scalar(select(Hospital).where(Hospital.code == HOSPITAL_A))
        for i in range(n):
            acc = Account(
                hospital_id=hospital.id,
                external_id=f"HIST-{i}",
                payload_sha256="0" * 64,
                source_system="test",
                guide_number=f"H-{i}",
                card_hash=uuid.uuid4().bytes * 2,
                card_last4="0000",
                patient_ref_hash=uuid.uuid4().bytes * 2,
                admission_at=datetime(2026, 9, 1, tzinfo=UTC),
                discharge_at=datetime(2026, 9, 2, tzinfo=UTC),
                closed_at=datetime(2026, 9, 5, tzinfo=UTC),
                care_type="INTERNACAO",
                main_procedure_code="31102379",
                cid_code="N20",
                total_billed=Decimal("10"),
                status=AccountStatus.FINALIZED,
                rejection_reasons=[],
            )
            acc.items = [
                AccountItem(
                    seq=1,
                    category=ItemCategory.MEDICAMENTO,
                    code="90247655",
                    description="IOPAMIRON",
                    performed_on=date(2026, 9, 1),
                    quantity=Decimal(qty),
                    unit_price=Decimal("4.27"),
                    total=Decimal(qty) * Decimal("4.27"),
                    counts_in_total=True,
                ),
            ]
            s.add(acc)


def test_ia_sugere_quantidade_atipica_e_auditor_decide(client, actors, platform):
    _history(6, "5")  # histórico: 5 ml de contraste; a conta traz 20 ml
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    ai = [f for f in detail["findings"] if f["source"] == "AI"]
    assert len(ai) == 1
    suggestion = ai[0]
    assert suggestion["status"] == "OPEN" and suggestion["severity"] == "NON_FATAL"  # nunca glosa sozinha
    assert suggestion["evidence"]["samples"] == 6 and suggestion["evidence"]["p95"] == 5.0
    assert Decimal(suggestion["suggested_amount"]) == Decimal("64.05")  # (20 - 5) × 4,27
    assert "Sugestão da IA" in suggestion["message"]
    assert not [g for g in detail["glosas"] if g["rule_code"] == "AI_QUANTITY_OUTLIER"]
    # Indicadores contam a sugestão da IA (filtro pela origem AI, não pelo código da regra)
    today = date.today().isoformat()
    summary = client.get(
        f"/api/v1/analytics/summary?start=2026-01-01&end={today}", headers=actors.gestor
    ).json()
    assert summary["ai_suggestions"] == {"OPEN": 1}


def test_ia_sem_historico_suficiente_nao_sugere(client, actors, platform):
    _history(2, "5")
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    assert not [f for f in detail["findings"] if f["source"] == "AI"]


def test_adaptador_tasy_pela_api(client, actors, platform):
    from tests.unit.test_adapters_and_xml import TASY_2018

    assert client.get("/api/v1/adapters", headers=actors.hospital_a).json() == {"tasy": ["2018", "2021"]}
    r = client.post("/api/v1/adapters/tasy/2018/accounts", json=TASY_2018, headers=actors.hospital_a)
    assert r.status_code == 202, r.text
    broken = {k: v for k, v in TASY_2018.items() if k != "nr_guia"}
    r = client.post("/api/v1/adapters/tasy/2018/accounts", json=broken, headers=actors.hospital_a)
    assert r.status_code == 422 and "nr_guia" in r.json()["detail"]
    assert (
        client.post("/api/v1/adapters/mv/1/accounts", json={}, headers=actors.hospital_a).status_code == 422
    )
