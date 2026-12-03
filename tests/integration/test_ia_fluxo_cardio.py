"""Fluxo completo da IA da pré-auditoria (S2-IA-05) com as contas do exemplo cardiovascular.

A conta entra pela API, o worker roda a pré-auditoria com o detector composto padrão e o auditor
decide cada sugestão. O código não sabe de cardiologia: o exemplo está só nos dados.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.fixtures.contas_cardio import CARDIO_CASES, D2, cardio_authorization, cardio_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration

NOTE = "Conferido com a prescrição e a descrição cirúrgica anexadas."


@pytest.fixture
def cardio(client, actors, platform):
    for case in CARDIO_CASES:
        r = client.put(
            "/api/v1/operadora/authorizations", json=cardio_authorization(case), headers=actors.operadora
        )
        assert r.status_code == 200, r.text
    return platform


def _receive_and_claim(client, actors, case):
    r = client.post("/api/v1/accounts", json=cardio_payload(case), headers=actors.hospital_a)
    assert r.status_code == 202, r.text
    account_id = r.json()["account_id"]
    run_worker()  # pré-auditoria real, com o detector padrão (composto)
    r = client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    assert r.status_code == 200, r.text
    return account_id, _detail(client, actors, account_id)


def _detail(client, actors, account_id):
    r = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor)
    assert r.status_code == 200, r.text
    return r.json()


def _decide(client, actors, finding, decision):
    r = client.post(
        f"/api/v1/audit/findings/{finding['id']}/decision",
        json={"decision": decision, "note": NOTE},
        headers=actors.auditor,
    )
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    ("case", "rule_code", "item_code", "amount"),
    [
        ("STENT", "AI_COST_ALTERNATIVE", "98000901", "4350.00"),
        ("VALVULA", "AI_THERAPEUTIC_REDUNDANCY", "98000102", "42.00"),
        ("REVASCULARIZACAO", "AI_PHASE_OUTLIER", "98000301", "70.00"),
    ],
)
def test_cada_conta_traz_so_a_sugestao_injetada(client, actors, cardio, case, rule_code, item_code, amount):
    _, detail = _receive_and_claim(client, actors, case)
    assert detail["status"] == "PENDING_REVIEW"
    # Autorizações coerentes: nenhuma regra fatal, nenhuma glosa antes do auditor
    assert detail["glosas"] == [] and all(f["status"] == "OPEN" for f in detail["findings"])

    ai = [f for f in detail["findings"] if f["source"] == "AI"]
    assert [f["rule_code"] for f in ai] == [rule_code]
    finding = ai[0]
    assert (finding["severity"], finding["glosa_type"]) == ("NON_FATAL", "ASSISTENCIAL")
    assert Decimal(finding["suggested_amount"]) == Decimal(amount)
    item = next(i for i in detail["items"] if i["id"] == finding["item_id"])
    assert item["code"] == item_code
    assert finding["message"].startswith("Sugestão da IA:") and finding["evidence"]  # RNF11


def test_fase_fora_do_esperado_aponta_a_linha_da_uti_e_nao_a_do_centro_cirurgico(client, actors, cardio):
    _, detail = _receive_and_claim(client, actors, "REVASCULARIZACAO")
    protamina = {i["performed_on"]: i for i in detail["items"] if i["code"] == "98000301"}
    assert {d: i["clinical_phase"] for d, i in protamina.items()} == {"2026-11-03": "INTRA_OP", D2: "POST_OP"}
    [finding] = [f for f in detail["findings"] if f["rule_code"] == "AI_PHASE_OUTLIER"]
    assert finding["item_id"] == protamina[D2]["id"]
    assert finding["evidence"]["check"] == "EXPECTED_PHASE"


def test_auditor_confirma_a_sugestao_da_ia_e_a_glosa_segue_para_o_hospital(client, actors, cardio):
    account_id, detail = _receive_and_claim(client, actors, "STENT")
    for finding in detail["findings"]:
        _decide(client, actors, finding, "CONFIRM" if finding["source"] == "AI" else "DISMISS")

    r = client.post(f"/api/v1/audit/accounts/{account_id}/complete-review", headers=actors.auditor)
    assert r.status_code == 200 and r.json()["status"] == "AWAITING_PROVIDER"
    [glosa] = _detail(client, actors, account_id)["glosas"]
    assert glosa["rule_code"] == "AI_COST_ALTERNATIVE" and glosa["origin"] == "AUDITOR_CONFIRMED"
    assert Decimal(glosa["amount"]) == Decimal("4350.00") and glosa["item_code"] == "98000901"
    assert glosa["glosa_type"] == "ASSISTENCIAL"


def test_auditor_descarta_a_sugestao_e_a_conta_finaliza_sem_glosa(client, actors, cardio):
    account_id, detail = _receive_and_claim(client, actors, "VALVULA")
    for finding in detail["findings"]:
        _decide(client, actors, finding, "DISMISS")
    r = client.post(f"/api/v1/audit/accounts/{account_id}/complete-review", headers=actors.auditor)
    assert r.status_code == 200 and r.json()["status"] == "FINALIZED"
    assert _detail(client, actors, account_id)["glosas"] == []
