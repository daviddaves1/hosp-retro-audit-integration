"""Contas sintéticas do EXEMPLO cardiovascular da IA da pré-auditoria (S2-IA). Nenhum dado real.

O código da IA é genérico; o cardiovascular é só o exemplo usado nos dados. As três contas seguem o
formato do relatório "Conta paciente" do Tasy (honorários, OPME, taxas, diárias e materiais e
medicamentos por setor e data) e trazem um caso injetado cada:

- ``STENT``: angioplastia com stent, com abciximabe (R$ 5.000) onde a tirofibana (R$ 650) é
  equivalente no catálogo → ``AI_COST_ALTERNATIVE``;
- ``VALVULA``: troca valvar, com omeprazol e pantoprazol no mesmo dia do pós-operatório →
  ``AI_THERAPEUTIC_REDUNDANCY``;
- ``REVASCULARIZACAO``: revascularização do miocárdio, com protamina (reversor da heparina, esperada
  só no intraoperatório) cobrada na UTI no dia seguinte → ``AI_PHASE_OUTLIER``.

Os códigos de procedimento (97000xxx), OPME (971xxxxx), materiais e taxas (972xxxxx) e medicamentos
(98xxxxxx, do catálogo de ``infra/seed/catalogo-farmacologico.json``) são FICTÍCIOS, assim como
guias, carteirinha, prontuários e CRMs. O dia 0 é a internação, o dia 1 a cirurgia e a alta é no dia 3.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from tests.fixtures.contas import CARD_A, HOSPITAL_A, declared_total

D0, D1, D2, D3 = "2026-11-02", "2026-11-03", "2026-11-04", "2026-11-05"
CENTRO_CIRURGICO, HEMODINAMICA = "Centro cirurgico", "Hemodinamica"
UTI, INTERNACAO = "UTI adulto", "Unidade de internacao"


def _lines(*rows: tuple[Any, ...]) -> list[dict[str, Any]]:
    """(categoria, código, descrição, dia, quantidade, valor unitário, extras) → itens numerados."""
    items = []
    for seq, (category, code, desc, day, qty, unit, extra) in enumerate(rows, 1):
        total = Decimal(qty) * Decimal(unit)
        items.append(
            {
                "seq": seq,
                "category": category,
                "code": code,
                "description": desc,
                "performed_on": day,
                "quantity": qty,
                "unit_price": unit,
                "total": f"{total:.2f}",
                **extra,
            }
        )
    return items


def _fee(code: str, desc: str, role: str, crm: str, unit: str) -> tuple[Any, ...]:
    extra = {"professional_role": role, "professional_council_id": crm, "access_route": "U"}
    return ("HONORARIO", code, desc, D1, "1", unit, extra)


def _med(code: str, desc: str, day: str, sector: str, qty: str, unit: str) -> tuple[Any, ...]:
    return ("MEDICAMENTO", code, desc, day, qty, unit, {"sector": sector, "unit": "un"})


def _mat(code: str, desc: str, day: str, sector: str, qty: str, unit: str) -> tuple[Any, ...]:
    return ("MATERIAL", code, desc, day, qty, unit, {"sector": sector, "unit": "un"})


STENT_PROCEDURE = "97000101"
VALVULA_PROCEDURE = "97000102"
REVASC_PROCEDURE = "97000103"

STENT_ITEMS = _lines(
    _fee(
        STENT_PROCEDURE, "Angioplastia coronariana com implante de stent", "CIRURGIAO", "CRM-9101", "1450.00"
    ),
    _fee(
        STENT_PROCEDURE,
        "Angioplastia coronariana com implante de stent",
        "PRIMEIRO_AUXILIAR",
        "CRM-9102",
        "435.00",
    ),
    ("OPME", "97100001", "Stent coronariano farmacologico", D1, "1", "8500.00", {"sector": HEMODINAMICA}),
    ("TAXA", "97200001", "Taxa de sala de hemodinamica", D1, "1", "780.00", {}),
    ("DIARIA", "97200002", "Diaria de UTI adulto", D1, "1", "1900.00", {}),
    ("DIARIA", "97200003", "Diaria de enfermaria", D2, "1", "320.00", {}),
    _mat("97200101", "Cateter guia 6F", D1, HEMODINAMICA, "1", "410.00"),
    _mat("97200102", "Fio guia coronario 0,014", D1, HEMODINAMICA, "1", "260.00"),
    _mat("97200103", "Introdutor arterial 6F", D1, HEMODINAMICA, "1", "95.00"),
    _med("98000201", "Heparina sodica 5.000 UI/ml", D1, HEMODINAMICA, "2", "18.50"),
    _med("98000901", "Abciximabe 2 mg/ml 5 ml", D1, HEMODINAMICA, "1", "5000.00"),  # caso: custo
    _med("98000202", "Enoxaparina 40 mg seringa", D2, UTI, "1", "46.00"),
    _med("98000101", "Omeprazol 40 mg injetavel", D2, UTI, "1", "28.00"),
)

VALVULA_ITEMS = _lines(
    _fee(VALVULA_PROCEDURE, "Troca valvar aortica", "CIRURGIAO", "CRM-9201", "3900.00"),
    _fee(VALVULA_PROCEDURE, "Troca valvar aortica", "PRIMEIRO_AUXILIAR", "CRM-9202", "1170.00"),
    (
        "OPME",
        "97100002",
        "Protese valvar aortica biologica",
        D1,
        "1",
        "18000.00",
        {"sector": CENTRO_CIRURGICO},
    ),
    ("TAXA", "97200004", "Taxa de sala cirurgica, porte anestesico 7", D1, "1", "1250.00", {}),
    ("DIARIA", "97200002", "Diaria de UTI adulto", D1, "2", "1900.00", {}),
    _med("98000202", "Enoxaparina 40 mg seringa", D0, INTERNACAO, "1", "46.00"),
    _mat("97200104", "Circuito de circulacao extracorporea", D1, CENTRO_CIRURGICO, "1", "2100.00"),
    _med("98000401", "Propofol 10 mg/ml 20 ml", D1, CENTRO_CIRURGICO, "3", "24.00"),
    _med("98000402", "Sevoflurano 250 ml", D1, CENTRO_CIRURGICO, "1", "690.00"),
    _med("98000501", "Rocuronio 10 mg/ml 5 ml", D1, CENTRO_CIRURGICO, "2", "38.00"),
    _med("98000601", "Fentanila 50 mcg/ml 10 ml", D1, CENTRO_CIRURGICO, "2", "12.00"),
    _med("98000201", "Heparina sodica 5.000 UI/ml", D1, CENTRO_CIRURGICO, "4", "18.50"),
    _med("98000301", "Protamina 1.000 UI/ml", D1, CENTRO_CIRURGICO, "2", "35.00"),
    _med("98000801", "Cefazolina sodica 1 g", D1, CENTRO_CIRURGICO, "2", "11.00"),
    _med("98000101", "Omeprazol 40 mg injetavel", D2, UTI, "1", "28.00"),
    _med("98000102", "Pantoprazol 40 mg injetavel", D2, UTI, "1", "42.00"),  # caso: redundância
    _med("98000701", "Norepinefrina 2 mg/ml 4 ml", D2, UTI, "2", "15.00"),
    _med("98000702", "Dobutamina 12,5 mg/ml 20 ml", D2, UTI, "1", "22.00"),
    _med("98000602", "Morfina 10 mg/ml", D2, UTI, "2", "9.50"),
)

REVASC_ITEMS = _lines(
    _fee(REVASC_PROCEDURE, "Revascularizacao do miocardio", "CIRURGIAO", "CRM-9301", "4200.00"),
    _fee(REVASC_PROCEDURE, "Revascularizacao do miocardio", "PRIMEIRO_AUXILIAR", "CRM-9302", "1260.00"),
    ("TAXA", "97200004", "Taxa de sala cirurgica, porte anestesico 7", D1, "1", "1250.00", {}),
    ("DIARIA", "97200002", "Diaria de UTI adulto", D1, "2", "1900.00", {}),
    _mat("97200104", "Circuito de circulacao extracorporea", D1, CENTRO_CIRURGICO, "1", "2100.00"),
    _med("98000401", "Propofol 10 mg/ml 20 ml", D1, CENTRO_CIRURGICO, "3", "24.00"),
    _med("98000403", "Etomidato 2 mg/ml 10 ml", D1, CENTRO_CIRURGICO, "1", "31.00"),
    _med("98000501", "Rocuronio 10 mg/ml 5 ml", D1, CENTRO_CIRURGICO, "2", "38.00"),
    _med("98000601", "Fentanila 50 mcg/ml 10 ml", D1, CENTRO_CIRURGICO, "2", "12.00"),
    _med("98000201", "Heparina sodica 5.000 UI/ml", D1, CENTRO_CIRURGICO, "4", "18.50"),
    _med("98000301", "Protamina 1.000 UI/ml", D1, CENTRO_CIRURGICO, "2", "35.00"),
    _med("98000801", "Cefazolina sodica 1 g", D1, CENTRO_CIRURGICO, "2", "11.00"),
    _med("98000301", "Protamina 1.000 UI/ml", D2, UTI, "2", "35.00"),  # caso: fora da fase
    _med("98000701", "Norepinefrina 2 mg/ml 4 ml", D2, UTI, "2", "15.00"),
    _med("98000703", "Amiodarona 50 mg/ml 3 ml", D2, UTI, "2", "8.00"),
    _med("98000202", "Enoxaparina 40 mg seringa", D3, INTERNACAO, "1", "46.00"),
)

# (nome, guia, procedimento principal, CID, itens, OPME autorizada)
CARDIO_CASES: dict[str, tuple[str, str, str, list[dict[str, Any]], list[str]]] = {
    "STENT": ("G-CARDIO-0001", STENT_PROCEDURE, "I21", STENT_ITEMS, ["97100001"]),
    "VALVULA": ("G-CARDIO-0002", VALVULA_PROCEDURE, "I35", VALVULA_ITEMS, ["97100002"]),
    "REVASCULARIZACAO": ("G-CARDIO-0003", REVASC_PROCEDURE, "I25", REVASC_ITEMS, []),
}


def cardio_payload(case: str, external_id: str | None = None) -> dict[str, Any]:
    guide, procedure, cid, items, _ = CARDIO_CASES[case]
    return {
        "external_id": external_id or f"CONTA-{case}",
        "guide_number": guide,
        "beneficiary_card_number": CARD_A,
        "patient_ref": f"PRONT-{case}",
        "admission_at": f"{D0}T10:00:00-03:00",
        "discharge_at": f"{D3}T11:00:00-03:00",
        "closed_at": "2026-11-10T16:00:00-03:00",
        "care_type": "INTERNACAO",
        "accommodation": "Apartamento",
        "main_procedure_code": procedure,
        "cid_code": cid,
        "declared_total": declared_total(items),
        "items": [dict(i) for i in items],
    }


def cardio_authorization(case: str) -> dict[str, Any]:
    guide, procedure, _, _, opme = CARDIO_CASES[case]
    return {
        "hospital_code": HOSPITAL_A,
        "guide_number": guide,
        "card_number": CARD_A,
        "contract_code": "PLANO-DEMO-LOCAL",
        "valid_until": "2026-11-30",
        "authorized_items": [{"code": c, "quantity": "1"} for c in (procedure, *opme)],
    }
