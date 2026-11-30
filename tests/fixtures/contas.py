"""Contas sintéticas para testes — NENHUM dado real de paciente.

A estrutura e os valores de catálogo (códigos e preços de itens) seguem a conta de internação usada
no levantamento de requisitos (ureterorrenolitotripsia, CID N20). Todos os identificadores
(guia, carteirinha, prontuário, conta, CRM) são fictícios.
"""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

HOSPITAL_A = "HOSP-A"
HOSPITAL_B = "HOSP-B"
CARD_A = "9000 0000 0000 0001"
GUIDE_A = "G-TESTE-0001"


def _item(
    seq: int, category: str, code: str, desc: str, day: str, qty: str, unit_price: str, total: str, **kw: Any
):
    return {
        "seq": seq,
        "category": category,
        "code": code,
        "description": desc,
        "performed_on": day,
        "quantity": qty,
        "unit_price": unit_price,
        "total": total,
        **kw,
    }


D1, D2 = "2026-10-07", "2026-10-08"

BASE_ITEMS: list[dict[str, Any]] = [
    # Honorários (pagos à parte: não entram no total geral)
    _item(
        1,
        "HONORARIO",
        "31102379",
        "Ureterorrenolitotripsia rigida unilateral",
        D1,
        "1",
        "1088.81",
        "1088.81",
        professional_role="CIRURGIAO",
        professional_council_id="CRM-0001",
        access_route="U",
    ),
    _item(
        2,
        "HONORARIO",
        "31102379",
        "Ureterorrenolitotripsia rigida unilateral",
        D1,
        "1",
        "326.64",
        "326.64",
        professional_role="PRIMEIRO_AUXILIAR",
        professional_council_id="CRM-0002",
        access_route="U",
    ),
    _item(
        3,
        "HONORARIO",
        "31102050",
        "Colocacao cistoscopica de duplo J",
        D1,
        "1",
        "91.25",
        "91.25",
        professional_role="CIRURGIAO",
        professional_council_id="CRM-0001",
        access_route="M",
    ),
    _item(
        4,
        "HONORARIO",
        "31102050",
        "Colocacao cistoscopica de duplo J",
        D1,
        "1",
        "27.38",
        "27.38",
        professional_role="PRIMEIRO_AUXILIAR",
        professional_council_id="CRM-0002",
        access_route="M",
    ),
    # OPME
    _item(
        5,
        "OPME",
        "57401",
        "KIT PARA URETERORRENOLITOTRIPSIA",
        D1,
        "1",
        "1000.00",
        "1000.00",
        sector="Posto 1",
    ),
    # Taxas
    _item(6, "TAXA", "60023120", "Taxa de sala cirurgica, porte anestesico 3", D1, "1", "331.21", "331.21"),
    _item(7, "TAXA", "60027169", "Aluguel de intensificador de imagem, por uso", D1, "1", "141.92", "141.92"),
    _item(8, "TAXA", "60023155", "Taxa de sala cirurgica, porte anestesico 6", D1, "1", "583.77", "583.77"),
    _item(9, "TAXA", "60034335", "Oxigenio, por hora", D1, "1", "1.48", "1.48"),
    _item(
        10, "TAXA", "60033860", "Taxa de uso de aparelho de endoscopia urologica", D1, "1", "155.03", "155.03"
    ),
    # Diária
    _item(
        11, "DIARIA", "60000635", "Diaria de enfermaria com alojamento conjunto", D1, "1", "140.52", "140.52"
    ),
    # Materiais (centro cirúrgico)
    _item(
        12,
        "MATERIAL",
        "78199131",
        "Filtro para ventilacao mecanica",
        D1,
        "1",
        "24.00",
        "24.00",
        sector="Centro cirurgico",
        unit="un",
    ),
    # Total propositalmente divergente: 2 x 0,46 = 0,92 mas cobrado 1,92 (regra fatal)
    _item(
        13,
        "MATERIAL",
        "78197953",
        "Compressas",
        D1,
        "2",
        "0.46",
        "1.92",
        sector="Centro cirurgico",
        unit="Pc",
    ),
    _item(
        14,
        "MATERIAL",
        "78200253",
        "LUVA CIRURGICA",
        D1,
        "2",
        "1.74",
        "3.48",
        sector="Centro cirurgico",
        unit="Par",
    ),
    _item(
        15,
        "MATERIAL",
        "78200253",
        "Luvas Cirurgicas",
        D1,
        "2",
        "1.74",
        "3.48",
        sector="Centro cirurgico",
        unit="Par",
    ),
    _item(
        16,
        "MATERIAL",
        "66257",
        "Sensor para monitorizacao do nivel de consciencia",
        D1,
        "1",
        "155.00",
        "155.00",
        sector="Centro cirurgico",
        unit="un",
    ),
    _item(
        17,
        "MATERIAL",
        "19160",
        "SERINGA DESC 20 ML UN",
        D1,
        "3",
        "0.65",
        "1.95",
        sector="Centro cirurgico",
        unit="un",
    ),
    # Medicamentos
    _item(
        18,
        "MEDICAMENTO",
        "90247655",
        "IOPAMIRON 755 MG/ML SOL INJ",
        D1,
        "20",
        "4.27",
        "85.40",
        sector="Centro cirurgico",
        unit="ml",
    ),
    _item(
        19,
        "MEDICAMENTO",
        "90330471",
        "SEVORANE INAL",
        D1,
        "20",
        "4.96",
        "99.20",
        sector="Centro cirurgico",
        unit="ml",
    ),
    _item(
        20,
        "MEDICAMENTO",
        "90096924",
        "DIPIRONA SODICA 500 MG/ML",
        D1,
        "2",
        "0.91",
        "1.82",
        sector="Unidade de internacao",
        unit="amp",
    ),
    _item(
        21,
        "MEDICAMENTO",
        "90096924",
        "DIPIRONA SODICA 500 MG/ML",
        D2,
        "1",
        "0.91",
        "0.91",
        sector="Unidade de internacao",
        unit="amp",
    ),
]


def declared_total(items: list[dict[str, Any]]) -> str:
    return str(sum(Decimal(i["total"]) for i in items if i["category"] != "HONORARIO"))


def account_payload(external_id: str = "CONTA-0001", **overrides: Any) -> dict[str, Any]:
    items = copy.deepcopy(overrides.pop("items", BASE_ITEMS))
    payload = {
        "external_id": external_id,
        "guide_number": GUIDE_A,
        "beneficiary_card_number": CARD_A,
        "patient_ref": "PRONT-000001",
        "admission_at": "2026-10-07T12:54:22-03:00",
        "discharge_at": "2026-10-08T09:05:56-03:00",
        "closed_at": "2026-10-23T16:05:24-03:00",
        "care_type": "INTERNACAO",
        "accommodation": "Enfermaria",
        "main_procedure_code": "31102379",
        "cid_code": "N20",
        "declared_total": declared_total(items),
        "items": items,
    }
    payload.update(overrides)
    return payload


AUTHORIZATION_A = {
    "hospital_code": HOSPITAL_A,
    "guide_number": GUIDE_A,
    "card_number": CARD_A,
    "contract_code": "PLANO-DEMO-LOCAL",
    "valid_until": "2026-10-31",
    "authorized_items": [
        {"code": "31102379", "quantity": "1"},
        {"code": "31102050", "quantity": "1"},
        {"code": "57401", "quantity": "1"},
    ],
}
