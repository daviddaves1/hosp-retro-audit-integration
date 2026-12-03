"""IA da pré-auditoria (S2-IA): fase da cirurgia, catálogo de referência e detectores."""

from __future__ import annotations

from decimal import Decimal

import pytest
from sqlalchemy import select

from hospaudit.domain.models import DrugCatalogEntry, SectorPhase
from hospaudit.seed import load, read_catalog
from tests.fixtures.contas import account_payload
from tests.integration.conftest import CATALOG, run_worker

pytestmark = pytest.mark.integration


def _detail(client, actors, payload):
    r = client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a)
    assert r.status_code == 202, r.text
    account_id = r.json()["account_id"]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    return client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()


# --- S2-IA-01: fase da cirurgia e catálogo ----------------------------------------------------
def test_pre_auditoria_grava_a_fase_inferida_pelo_setor_e_pela_data(client, actors, platform):
    detail = _detail(client, actors, account_payload())
    phases = {i["seq"]: i["clinical_phase"] for i in detail["items"]}
    intra = {1, 2, *range(12, 20)}  # honorários do procedimento principal e itens do Centro cirúrgico
    assert {s for s, p in phases.items() if p == "INTRA_OP"} == intra
    assert phases[21] == "POST_OP"  # Unidade de internação no dia seguinte à cirurgia
    # Internação/Posto no mesmo dia da cirurgia, sem hora, e itens sem setor: fase desconhecida
    assert phases[5] is None and phases[20] is None and phases[11] is None and phases[3] is None


def test_fase_e_hora_enviadas_pela_conta_sao_preservadas(client, actors, platform):
    payload = account_payload("CONTA-FASE")
    payload["items"][19] |= {"clinical_phase": "PRE_OP", "performed_at": "2026-10-07T09:15:00-03:00"}
    payload["items"][17] |= {"clinical_phase": "POST_OP"}  # enviada vence o setor (Centro cirúrgico)
    detail = _detail(client, actors, payload)
    items = {i["seq"]: i for i in detail["items"]}
    assert items[20]["clinical_phase"] == "PRE_OP"
    assert items[20]["performed_at"].startswith("2026-10-07T12:15:00")  # guardado em UTC
    assert items[18]["clinical_phase"] == "POST_OP"


def test_carga_do_catalogo_e_idempotente_e_atualiza_o_que_mudou(session, platform):
    drugs = session.scalars(select(DrugCatalogEntry)).all()
    assert len(drugs) == 18 and session.scalars(select(SectorPhase)).all()
    abciximab = session.get(DrugCatalogEntry, "98000901")
    assert abciximab.reference_price == Decimal("5000.0000")
    assert abciximab.expected_phases == ["INTRA_OP", "POST_OP"]
    # "Centro cirúrgico" é gravado normalizado (sem acento), como o classificador compara
    assert session.get(SectorPhase, "centro cirurgico") is not None

    data = read_catalog(CATALOG)
    again = load(session, data)
    assert (again["drugs"], again["sector_phases"], again["rules"]) == (0, 0, 0)

    data["drugs"] = [
        d | {"reference_price": "4800.00"} if d["code"] == "98000901" else d for d in data["drugs"]
    ]
    assert load(session, data)["drugs"] == 1
    session.flush()
    session.refresh(abciximab)
    assert abciximab.reference_price == Decimal("4800.0000")
