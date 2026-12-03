"""S2-IA-01: fase da cirurgia, campos opcionais da conta e catálogo de referência."""

from __future__ import annotations

import copy
import json
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from hospaudit.adapters.base import get_adapter
from hospaudit.domain.clock import LOCAL_TZ
from hospaudit.domain.enums import ClinicalPhase, ItemCategory, SectorKind
from hospaudit.domain.models import Account, AccountItem
from hospaudit.ingestion.schemas import AccountIn
from hospaudit.ingestion.service import payload_fingerprint
from hospaudit.rules_engine.clinical_phase import (
    PhaseContext,
    SectorMap,
    infer_clinical_phase,
    normalize,
    procedure_moment,
)
from hospaudit.seed import read_catalog
from tests.fixtures.contas import account_payload
from tests.unit.test_adapters_and_xml import TASY_2018, TASY_2021

SEED = Path(__file__).resolve().parents[2] / "infra" / "seed"
SECTORS = SectorMap.from_rows(
    [
        ("Centro cirúrgico", SectorKind.SURGICAL),
        ("Hemodinâmica", SectorKind.SURGICAL),
        ("Unidade de internação", SectorKind.WARD),
        ("UTI", SectorKind.WARD),
        ("UTI cirurgica", SectorKind.SURGICAL),  # só para provar que o trecho mais longo vence
    ]
)
PROC = "30900001"
D0, D1, D2 = date(2026, 10, 9), date(2026, 10, 10), date(2026, 10, 11)


def _item(
    category: ItemCategory = ItemCategory.MEDICAMENTO,
    *,
    code: str = "98000101",
    day: date = D1,
    sector: str | None = None,
    at: datetime | None = None,
    phase: ClinicalPhase | None = None,
) -> AccountItem:
    return AccountItem(
        seq=1,
        category=category,
        code=code,
        description="x",
        performed_on=day,
        sector=sector,
        quantity=Decimal("1"),
        unit_price=Decimal("1"),
        total=Decimal("1"),
        performed_at=at,
        clinical_phase=phase,
    )


def _ctx(day: date | None = D1, at: datetime | None = None) -> PhaseContext:
    return PhaseContext(SECTORS, PROC, day, at)


def test_normaliza_acento_caixa_e_pontuacao():
    assert normalize("  Centro Cirúrgico - 2º andar ") == "centro cirurgico 2o andar"
    assert normalize("HEMODINÂMICA") == "hemodinamica"


def test_setor_reconhecido_por_palavras_inteiras_e_trecho_mais_longo():
    assert SECTORS.classify("CENTRO CIRURGICO") is SectorKind.SURGICAL
    assert SECTORS.classify("Unidade de Internação - Posto 3") is SectorKind.WARD
    assert SECTORS.classify("UTI Coronariana") is SectorKind.WARD
    assert SECTORS.classify("UTI Cirúrgica") is SectorKind.SURGICAL
    assert SECTORS.classify("Constituição") is None  # "uti" no meio da palavra não conta
    assert SECTORS.classify("Farmácia") is None
    assert SECTORS.classify(None) is None


def test_dia_do_procedimento_pelo_honorario_ou_pelo_setor_cirurgico():
    account = Account(main_procedure_code=PROC)
    fee = _item(ItemCategory.HONORARIO, code=PROC, day=D1)
    surgical = _item(day=D0, sector="Centro cirúrgico", at=datetime(2026, 10, 9, 8, tzinfo=LOCAL_TZ))
    # Honorário do procedimento principal define o dia, mesmo havendo setor cirúrgico antes
    assert procedure_moment(account, [surgical, fee], SECTORS) == (D1, None)
    # Sem honorário: primeiro dia com item em setor cirúrgico, com a hora quando houver
    assert procedure_moment(account, [surgical], SECTORS) == (D0, surgical.performed_at)
    assert procedure_moment(account, [_item(sector="UTI")], SECTORS) == (None, None)


@pytest.mark.parametrize(
    ("item", "expected"),
    [
        (_item(sector="Centro cirúrgico", day=D2), ClinicalPhase.INTRA_OP),
        (_item(sector="Hemodinâmica"), ClinicalPhase.INTRA_OP),
        (_item(ItemCategory.HONORARIO, code=PROC), ClinicalPhase.INTRA_OP),
        (_item(sector="Unidade de internação", day=D0), ClinicalPhase.PRE_OP),
        (_item(sector="UTI", day=D2), ClinicalPhase.POST_OP),
        (_item(sector="UTI", day=D1), None),  # mesmo dia sem hora: não se inventa pré nem pós
        (_item(sector="Farmácia", day=D2), None),  # setor desconhecido
        (_item(sector=None, day=D2), None),
        (_item(sector="Centro cirúrgico", phase=ClinicalPhase.POST_OP), ClinicalPhase.POST_OP),  # enviada
    ],
)
def test_infere_fase_pelo_setor_e_pela_data(item, expected):
    assert infer_clinical_phase(item, _ctx()) is expected


def test_mesmo_dia_usa_a_hora_dos_dois_lados():
    surgery = datetime(2026, 10, 10, 10, tzinfo=LOCAL_TZ)
    before = _item(sector="UTI", at=datetime(2026, 10, 10, 7, tzinfo=LOCAL_TZ))
    after = _item(sector="UTI", at=datetime(2026, 10, 10, 15, tzinfo=LOCAL_TZ))
    assert infer_clinical_phase(before, _ctx(at=surgery)) is ClinicalPhase.PRE_OP
    assert infer_clinical_phase(after, _ctx(at=surgery)) is ClinicalPhase.POST_OP
    assert infer_clinical_phase(after, _ctx(at=None)) is None  # sem a hora do procedimento


def test_sem_procedimento_cirurgico_internacao_fica_sem_fase():
    assert infer_clinical_phase(_item(sector="UTI", day=D2), _ctx(day=None)) is None


# --- Ingestão: campos opcionais sem quebrar contas antigas -----------------------------------
# Impressão digital da conta de teste ANTES dos campos novos (capturada na versão 2.1.0).
FINGERPRINT_2_1_0 = "ed94cb98d8c04c7d3eca9e48bb0f08ed0dbbba4a56eb62d39ad98e4333466916"


def test_reenvio_de_conta_antiga_continua_com_a_mesma_impressao_digital():
    assert payload_fingerprint(AccountIn.model_validate(account_payload())) == FINGERPRINT_2_1_0


def test_campos_novos_preenchidos_entram_na_impressao_digital():
    payload = account_payload()
    payload["items"][0]["clinical_phase"] = "INTRA_OP"
    payload["items"][0]["performed_at"] = "2026-10-07T13:30:00-03:00"
    account = AccountIn.model_validate(payload)
    assert account.items[0].clinical_phase is ClinicalPhase.INTRA_OP
    assert payload_fingerprint(account) != FINGERPRINT_2_1_0


def test_performed_at_tem_que_ser_do_dia_do_item():
    payload = account_payload()
    payload["items"][0]["performed_at"] = "2026-10-08T13:30:00-03:00"  # item é de 07/10
    with pytest.raises(ValidationError, match="mesmo dia"):
        AccountIn.model_validate(payload)
    # 23h30 de Brasília em 07/10 já é 08/10 em UTC: vale a data local
    payload["items"][0]["performed_at"] = "2026-10-08T02:30:00+00:00"
    assert AccountIn.model_validate(payload).items[0].performed_at is not None
    payload["items"][0]["clinical_phase"] = "DURANTE"
    with pytest.raises(ValidationError):
        AccountIn.model_validate(payload)


def test_tasy_aceita_hora_e_fase_opcionais_nas_duas_versoes():
    adapter = get_adapter("tasy")
    for version, raw, when in (
        ("2021", TASY_2021, "2026-10-07T14:10:00"),
        ("2018", TASY_2018, "07/10/2026 14:10:00"),
    ):
        payload = copy.deepcopy(raw)
        payload["opme"][0] |= {"dt_execucao": when, "ie_fase": "INTRA_OP"}
        opme = adapter.to_canonical(payload, version).items[1]
        assert opme.clinical_phase is ClinicalPhase.INTRA_OP
        assert opme.performed_at == datetime(2026, 10, 7, 14, 10, tzinfo=LOCAL_TZ)
        assert adapter.to_canonical(raw, version).items[1].performed_at is None  # sem os campos


# --- Catálogo de referência ------------------------------------------------------------------
def test_catalogo_inicial_inclui_o_farmacologico():
    data = read_catalog(SEED / "catalogo-inicial.json")
    included = json.loads((SEED / "catalogo-farmacologico.json").read_text(encoding="utf-8"))
    assert data["drugs"] == included["drugs"] and data["sector_phases"] == included["sector_phases"]
    assert {r["code"] for r in data["rules"]} >= {"VALOR_ITEM_DIVERGENTE", "ALTO_CUSTO_JUSTIFICATIVA"}
    assert "includes" not in data


@pytest.mark.parametrize(
    "name", ["../catalogo-inicial.json", "/etc/passwd", "outro.txt", 7, "nao-existe.json"]
)
def test_include_so_da_mesma_pasta_e_json_existente(tmp_path, name):
    catalog = tmp_path / "c.json"
    catalog.write_text(json.dumps({"includes": [name]}), encoding="utf-8")
    with pytest.raises(SystemExit):
        read_catalog(catalog)


def test_include_nao_pode_ter_outros_includes(tmp_path):
    (tmp_path / "b.json").write_text(json.dumps({"includes": ["c.json"]}), encoding="utf-8")
    catalog = tmp_path / "a.json"
    catalog.write_text(json.dumps({"includes": ["b.json"]}), encoding="utf-8")
    with pytest.raises(SystemExit, match="outros includes"):
        read_catalog(catalog)
