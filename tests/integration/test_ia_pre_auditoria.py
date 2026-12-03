"""IA da pré-auditoria (S2-IA): fase da cirurgia, catálogo de referência e detectores."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from sqlalchemy import select

from hospaudit.audit.pre_audit import run_pre_audit
from hospaudit.db import get_sessionmaker
from hospaudit.domain.enums import AccountStatus, ItemCategory
from hospaudit.domain.models import Account, AccountItem, DrugCatalogEntry, Hospital, SectorPhase
from hospaudit.rules_engine.anomaly import CostEffectivenessDetector, TherapeuticRedundancyDetector
from hospaudit.rules_engine.drug_catalog import DrugCatalog
from hospaudit.seed import load, read_catalog
from tests.fixtures.contas import BASE_ITEMS, HOSPITAL_A, _item, account_payload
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


# --- S2-IA-02: redundância terapêutica ---------------------------------------------------------
def _with_items(external_id, *extra):
    items = [*BASE_ITEMS, *(_item(len(BASE_ITEMS) + n, *args, **kw) for n, (args, kw) in enumerate(extra, 1))]
    return account_payload(external_id, items=items)


def _pre_audit_with(client, actors, payload, detector):
    """Recebe a conta pela API e roda a pré-auditoria real com o detector informado."""
    r = client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a)
    assert r.status_code == 202, r.text
    account_id = r.json()["account_id"]
    with get_sessionmaker()() as s, s.begin():
        run_pre_audit(s, uuid.UUID(account_id), detector=detector)
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    return client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()


IBP_POS_OP = [
    (
        ("MEDICAMENTO", "98000101", "Omeprazol 40 mg injetável", "2026-10-08", "1", "28.00", "28.00"),
        {"sector": "Unidade de internacao"},
    ),
    (
        ("MEDICAMENTO", "98000102", "Pantoprazol 40 mg injetável", "2026-10-08", "1", "42.00", "42.00"),
        {"sector": "Unidade de internacao"},
    ),
]


def test_redundancia_terapeutica_vira_sugestao_aberta_para_o_auditor(client, actors, platform):
    detail = _pre_audit_with(
        client, actors, _with_items("CONTA-IBP", *IBP_POS_OP), TherapeuticRedundancyDetector()
    )
    ai = [f for f in detail["findings"] if f["source"] == "AI"]
    assert len(ai) == 1
    finding = ai[0]
    assert finding["rule_code"] == "AI_THERAPEUTIC_REDUNDANCY"
    assert (finding["status"], finding["severity"], finding["glosa_type"]) == (
        "OPEN",
        "NON_FATAL",
        "ASSISTENCIAL",
    )
    assert Decimal(finding["suggested_amount"]) == Decimal("42.00")
    pantoprazol = next(i for i in detail["items"] if i["code"] == "98000102")
    assert finding["item_id"] == pantoprazol["id"]
    assert finding["evidence"]["clinical_phase"] == "POST_OP"  # fase inferida antes dos detectores
    assert finding["evidence"]["kept_active_ingredient"] == "omeprazol"
    assert not [g for g in detail["glosas"] if g["rule_code"] == "AI_THERAPEUTIC_REDUNDANCY"]  # sem auditor


def test_catalogo_em_memoria_traz_so_a_conta_e_as_alternativas(session, platform):
    catalog = DrugCatalog.load(session, ["98000101", "98000901", "NAO-EXISTE"])
    omeprazol, abciximab = catalog.get("98000101"), catalog.get("98000901")
    assert [d.code for d in catalog.equivalents(omeprazol)] == ["98000102", "98000103"]
    assert [d.code for d in catalog.equivalents(abciximab)] == ["98000902"]
    assert catalog.get("98000201") is None  # heparina: nem da conta nem alternativa
    assert catalog.get("NAO-EXISTE") is None
    assert DrugCatalog.load(session, []).get("98000101") is None


# --- S2-IA-03: custo-efetividade ---------------------------------------------------------------
ABCIXIMABE_INTRA = (
    ("MEDICAMENTO", "98000901", "Abciximabe 2 mg/ml 5 ml", "2026-10-07", "1", "5000.00", "5000.00"),
    {"sector": "Hemodinamica"},
)


def _history_with(codes_per_account: list[str], procedure: str = "31102379") -> None:
    """Contas finalizadas do mesmo procedimento, cada uma com o item de código informado."""
    with get_sessionmaker()() as s, s.begin():
        hospital = s.scalar(select(Hospital).where(Hospital.code == HOSPITAL_A))
        for n, code in enumerate(codes_per_account):
            acc = Account(
                hospital_id=hospital.id,
                external_id=f"HIST-{procedure}-{n}",
                payload_sha256="0" * 64,
                source_system="test",
                guide_number=f"HC-{procedure}-{n}",
                card_hash=uuid.uuid4().bytes * 2,
                card_last4="0000",
                patient_ref_hash=uuid.uuid4().bytes * 2,
                admission_at=datetime(2026, 9, 1, tzinfo=UTC),
                discharge_at=datetime(2026, 9, 2, tzinfo=UTC),
                closed_at=datetime(2026, 9, 5, tzinfo=UTC),
                care_type="INTERNACAO",
                main_procedure_code=procedure,
                cid_code="I21",
                total_billed=Decimal("650"),
                status=AccountStatus.FINALIZED,
                rejection_reasons=[],
            )
            acc.items = [
                AccountItem(
                    seq=1,
                    category=ItemCategory.MEDICAMENTO,
                    code=code,
                    description=code,
                    performed_on=date(2026, 9, 1),
                    quantity=Decimal("1"),
                    unit_price=Decimal("650"),
                    total=Decimal("650"),
                    counts_in_total=True,
                )
            ]
            s.add(acc)


def _cost_findings(detail):
    return [f for f in detail["findings"] if f["rule_code"] == "AI_COST_ALTERNATIVE"]


def test_item_caro_com_equivalente_barato_vira_sugestao_sem_historico(client, actors, platform):
    detail = _pre_audit_with(
        client,
        actors,
        _with_items("CONTA-CUSTO", ABCIXIMABE_INTRA),
        CostEffectivenessDetector.from_settings(),
    )
    [finding] = _cost_findings(detail)
    assert (finding["source"], finding["status"], finding["severity"], finding["glosa_type"]) == (
        "AI",
        "OPEN",
        "NON_FATAL",
        "ASSISTENCIAL",
    )
    assert Decimal(finding["suggested_amount"]) == Decimal("4350.00")
    abciximabe = next(i for i in detail["items"] if i["code"] == "98000901")
    assert finding["item_id"] == abciximabe["id"]
    ev = finding["evidence"]
    assert ev["alternative"]["code"] == "98000902" and ev["alternative"]["active_ingredient"] == "tirofibana"
    assert ev["equivalence_group"] == "INIBIDOR_GP_IIB_IIIA"
    assert ev["history"] == {"accounts": 0, "with_alternative": 0, "sufficient": False}
    assert "R$ 650,00" in finding["message"] and "contas anteriores" not in finding["message"]
    assert not [g for g in detail["glosas"] if g["rule_code"] == "AI_COST_ALTERNATIVE"]  # só o auditor


def test_historico_do_procedimento_entra_como_evidencia(client, actors, platform):
    # 6 contas do mesmo procedimento: 5 usaram tirofibana e 1 abciximabe; outra cirurgia não conta
    _history_with(["98000902"] * 5 + ["98000901"])
    _history_with(["98000902"] * 3, procedure="40000000")
    detail = _pre_audit_with(
        client,
        actors,
        _with_items("CONTA-CUSTO-H", ABCIXIMABE_INTRA),
        CostEffectivenessDetector.from_settings(),
    )
    [finding] = _cost_findings(detail)
    assert finding["evidence"]["history"] == {"accounts": 6, "with_alternative": 5, "sufficient": True}
    assert "usada em 83% das 6 contas anteriores deste procedimento" in finding["message"]


def test_conta_com_a_alternativa_barata_nao_gera_sugestao(client, actors, platform):
    tirofibana = (
        ("MEDICAMENTO", "98000902", "Tirofibana 0,25 mg/ml 50 ml", "2026-10-07", "1", "650.00", "650.00"),
        {"sector": "Hemodinamica"},
    )
    detail = _pre_audit_with(
        client, actors, _with_items("CONTA-CUSTO-OK", tirofibana), CostEffectivenessDetector.from_settings()
    )
    assert _cost_findings(detail) == []
