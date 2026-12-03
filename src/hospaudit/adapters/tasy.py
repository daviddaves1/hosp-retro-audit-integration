"""Adaptador do Tasy (Philips) — versões 2018 e 2021.

ATENÇÃO: o leiaute real de exportação do Tasy ainda não foi obtido. Este formato foi modelado a
partir do espelho impresso da "Conta paciente" (seções Honorários, Órtese e Prótese, Taxas, Diárias,
Materiais e Medicamentos) e serve para demonstrar o isolamento por versão (RNF08). Ao receber o
leiaute oficial, só este arquivo muda.

Diferenças simuladas entre versões:
- 2018: datas ``dd/mm/aaaa HH:MM:SS`` em horário local, valores como texto com vírgula decimal
  (``"1.088,81"``), carteirinha em ``nr_carteira`` e data da conta em ``dt_conta``.
- 2021: datas ISO 8601, valores numéricos, carteirinha em ``cd_carteirinha`` e ``dt_fechamento``.

Opcionais por item, nas duas versões (S2-IA): ``dt_execucao`` (data e hora de execução) e
``ie_fase`` (``PRE_OP``, ``INTRA_OP`` ou ``POST_OP``). Sem eles, a fase é inferida pelo setor
(``ds_setor``) e pela data. Nomes também modelados, a confirmar com o leiaute oficial.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from hospaudit.adapters.base import AdapterError, register
from hospaudit.domain.clock import LOCAL_TZ
from hospaudit.domain.enums import ItemCategory
from hospaudit.ingestion.schemas import AccountIn

_SECTIONS: list[tuple[str, ItemCategory]] = [
    ("honorarios", ItemCategory.HONORARIO),
    ("opme", ItemCategory.OPME),
    ("taxas", ItemCategory.TAXA),
    ("diarias", ItemCategory.DIARIA),
    ("materiais", ItemCategory.MATERIAL),
    ("medicamentos", ItemCategory.MEDICAMENTO),
]

_CARE_TYPES = {"1": "INTERNACAO", "2": "AMBULATORIAL", "3": "URGENCIA"}


def _money_2018(value: Any) -> Decimal:
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    text = str(value).strip().replace(".", "").replace(",", ".")
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise AdapterError(f"valor numérico inválido: {value!r}") from exc


def _money_2021(value: Any) -> Decimal:
    try:
        return Decimal(str(value))
    except InvalidOperation as exc:
        raise AdapterError(f"valor numérico inválido: {value!r}") from exc


def _dt_2018(value: str) -> datetime:
    try:
        return datetime.strptime(value.strip(), "%d/%m/%Y %H:%M:%S").replace(tzinfo=LOCAL_TZ)
    except (ValueError, AttributeError) as exc:
        raise AdapterError(f"data/hora inválida: {value!r}") from exc


def _dt_2021(value: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError, TypeError) as exc:
        raise AdapterError(f"data/hora inválida: {value!r}") from exc
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=LOCAL_TZ)


def _date_2018(value: str) -> date:
    try:
        return datetime.strptime(value.strip()[:10], "%d/%m/%Y").date()  # noqa: DTZ007 - só a data
    except (ValueError, AttributeError) as exc:
        raise AdapterError(f"data inválida: {value!r}") from exc


def _date_2021(value: str) -> date:
    try:
        return date.fromisoformat(value[:10])
    except (ValueError, TypeError) as exc:
        raise AdapterError(f"data inválida: {value!r}") from exc


def _req(data: dict[str, Any], key: str) -> Any:
    if key not in data or data[key] in (None, ""):
        raise AdapterError(f"campo obrigatório ausente no formato Tasy: {key}")
    return data[key]


class TasyAdapter:
    system = "tasy"
    versions: tuple[str, ...] = ("2018", "2021")

    def to_canonical(self, payload: dict[str, Any], version: str) -> AccountIn:
        if version not in self.versions:
            raise AdapterError(f"versão do Tasy não suportada: {version}")
        legacy = version == "2018"
        money = _money_2018 if legacy else _money_2021
        to_dt = _dt_2018 if legacy else _dt_2021
        to_date = _date_2018 if legacy else _date_2021

        items: list[dict[str, Any]] = []
        seq = 0
        for section, category in _SECTIONS:
            for raw in payload.get(section) or []:
                if not isinstance(raw, dict):
                    raise AdapterError(f"item inválido na seção {section}")
                seq += 1
                quantity = money(_req(raw, "qt"))
                if category is ItemCategory.HONORARIO:
                    total = money(_req(raw, "vl_medico"))
                    unit_price = (total / quantity).quantize(Decimal("0.0001")) if quantity else total
                    code, description = _req(raw, "cd_procedimento"), _req(raw, "ds_procedimento")
                elif category in (ItemCategory.TAXA, ItemCategory.DIARIA):
                    total = money(_req(raw, "vl_total"))
                    unit_price = money(raw.get("vl_unitario", total / quantity if quantity else total))
                    code, description = _req(raw, "cd_item"), _req(raw, "ds_item")
                else:
                    total = money(_req(raw, "vl_total"))
                    unit_price = money(_req(raw, "vl_unitario"))
                    code, description = _req(raw, "cd_material"), _req(raw, "ds_material")
                items.append(
                    {
                        "seq": seq,
                        "category": category,
                        "code": str(code),
                        "description": str(description)[:300],
                        "performed_on": to_date(_req(raw, "dt")),
                        "sector": raw.get("ds_setor"),
                        "quantity": quantity,
                        "unit": raw.get("ds_unidade"),
                        "unit_price": unit_price,
                        "total": total,
                        "professional_role": raw.get("ds_funcao"),
                        "professional_council_id": raw.get("nr_crm"),
                        "access_route": raw.get("ie_via"),
                        "performed_at": to_dt(raw["dt_execucao"]) if raw.get("dt_execucao") else None,
                        "clinical_phase": raw.get("ie_fase") or None,
                    }
                )

        card = _req(payload, "nr_carteira" if legacy else "cd_carteirinha")
        closed = _req(payload, "dt_conta" if legacy else "dt_fechamento")
        canonical = {
            "external_id": str(_req(payload, "nr_conta")),
            "guide_number": str(_req(payload, "nr_guia")),
            "beneficiary_card_number": str(card),
            "patient_ref": str(_req(payload, "nr_prontuario")),
            "admission_at": to_dt(_req(payload, "dt_entrada")),
            "discharge_at": to_dt(_req(payload, "dt_saida")),
            "closed_at": to_dt(closed),
            "care_type": _CARE_TYPES.get(str(payload.get("ie_tipo_atendimento", "1")), "INTERNACAO"),
            "accommodation": payload.get("ds_acomodacao"),
            "main_procedure_code": str(_req(payload, "cd_procedimento_principal")),
            "cid_code": str(_req(payload, "cd_cid_principal")),
            "declared_total": money(_req(payload, "vl_total_geral")),
            "items": items,
        }
        try:
            return AccountIn.model_validate(canonical)
        except ValidationError as exc:
            fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
            raise AdapterError(f"conta Tasy inconsistente nos campos: {', '.join(fields)}") from exc


register(TasyAdapter())
