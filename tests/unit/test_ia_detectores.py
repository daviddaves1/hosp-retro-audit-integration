"""Detectores da IA da pré-auditoria (S2-IA) sobre itens em memória, sem banco."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from hospaudit.domain.enums import ClinicalPhase, ItemCategory
from hospaudit.domain.models import AccountItem
from hospaudit.rules_engine.anomaly import (
    AI_COST_CODE,
    AI_REDUNDANCY_CODE,
    brl,
    find_cost_alternatives,
    find_redundancies,
)
from hospaudit.rules_engine.drug_catalog import DrugCatalog, DrugInfo
from tests.fixtures.contas import BASE_ITEMS

D1, D2 = date(2026, 10, 10), date(2026, 10, 11)
INTRA, POST = ClinicalPhase.INTRA_OP, ClinicalPhase.POST_OP

CATALOG = DrugCatalog(
    [
        DrugInfo("OME", "Omeprazol 40 mg", "omeprazol", "IBP", "IBP_INJ", Decimal("28")),
        DrugInfo("OME-VO", "Omeprazol 20 mg cápsula", "omeprazol", "IBP", None, Decimal("2"), route="VO"),
        DrugInfo("PAN", "Pantoprazol 40 mg", "pantoprazol", "IBP", "IBP_INJ", Decimal("42")),
        DrugInfo("ESO", "Esomeprazol 40 mg", "esomeprazol", "IBP", "IBP_INJ", Decimal("61")),
        DrugInfo("HEP", "Heparina", "heparina", "ANTICOAG", None, Decimal("18")),
        DrugInfo("ENO", "Enoxaparina", "enoxaparina", "ANTICOAG", None, Decimal("46")),
        DrugInfo("PRO", "Propofol", "propofol", "ANEST", combination_allowed=True),
        DrugInfo("SEV", "Sevoflurano", "sevoflurano", "ANEST", combination_allowed=True),
    ]
)


def med(
    seq: int,
    code: str,
    total: str,
    *,
    day: date = D1,
    phase: ClinicalPhase | None = None,
    category: ItemCategory = ItemCategory.MEDICAMENTO,
) -> AccountItem:
    return AccountItem(
        seq=seq,
        category=category,
        code=code,
        description=next((d.name for d in [CATALOG.get(code)] if d), code),
        performed_on=day,
        sector="UTI",
        quantity=Decimal("1"),
        unit_price=Decimal(total),
        total=Decimal(total),
        clinical_phase=phase,
    )


def test_formata_reais_no_padrao_brasileiro():
    assert brl(Decimal("4350")) == "R$ 4.350,00"
    assert brl(Decimal("0.5")) == "R$ 0,50"
    assert brl(Decimal("1234567.891")) == "R$ 1.234.567,89"


# --- TherapeuticRedundancyDetector -------------------------------------------------------------
def test_dois_ibp_no_mesmo_dia_mantem_o_mais_barato():
    ome, pan = med(1, "OME", "28.00"), med(2, "PAN", "42.00")
    hits = find_redundancies([ome, pan], CATALOG)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.code == AI_REDUNDANCY_CODE and hit.item is pan and hit.amount == Decimal("42.00")
    assert hit.evidence["kept_active_ingredient"] == "omeprazol"
    assert hit.evidence["redundant_active_ingredient"] == "pantoprazol"
    assert hit.evidence["therapeutic_class"] == "IBP" and hit.evidence["date"] == "2026-10-10"
    assert [i["code"] for i in hit.evidence["items"]] == ["OME", "PAN"]
    # Mensagem legível para o auditor (RNF11): o que, por quê, quanto e o que conferir
    assert hit.message.startswith("Sugestão da IA: Pantoprazol 40 mg (pantoprazol)")
    assert "mesmo dia (10/10/2026)" in hit.message and "R$ 42,00" in hit.message
    assert "prescrição" in hit.message


def test_tres_principios_ativos_geram_uma_sugestao_por_item_redundante():
    items = [med(1, "ESO", "61.00"), med(2, "OME", "28.00"), med(3, "PAN", "42.00"), med(4, "PAN", "42.00")]
    hits = find_redundancies(items, CATALOG)
    assert sorted(h.item.seq for h in hits) == [1, 3, 4]  # omeprazol (mais barato) fica
    assert sum(h.amount for h in hits) == Decimal("145.00")


def test_mantem_o_principio_ativo_de_menor_custo_total_no_grupo():
    # Duas ampolas de omeprazol (56) custam mais que uma de pantoprazol (42): sai o omeprazol
    items = [med(1, "OME", "28.00"), med(2, "OME", "28.00"), med(3, "PAN", "42.00")]
    hits = find_redundancies(items, CATALOG)
    assert sorted(h.item.seq for h in hits) == [1, 2]
    assert {h.evidence["kept_active_ingredient"] for h in hits} == {"pantoprazol"}


def test_nao_e_redundancia():
    cases = {
        "mesmo princípio ativo em vias diferentes (IV → VO)": [med(1, "OME", "28"), med(2, "OME-VO", "2")],
        "dias diferentes": [med(1, "OME", "28"), med(2, "PAN", "42", day=D2)],
        "classes diferentes": [med(1, "OME", "28"), med(2, "HEP", "18")],
        "terapia combinada permitida no catálogo": [med(1, "PRO", "24"), med(2, "SEV", "690")],
        "troca entre fases no mesmo dia": [med(1, "HEP", "18", phase=INTRA), med(2, "ENO", "46", phase=POST)],
        "item fora do catálogo": [med(1, "OME", "28"), med(2, "XYZ", "42")],
        "material com código de medicamento": [
            med(1, "OME", "28"),
            med(2, "PAN", "42", category=ItemCategory.MATERIAL),
        ],
    }
    for name, items in cases.items():
        assert find_redundancies(items, CATALOG) == [], name


def test_item_sem_fase_conhecida_concorre_com_todas_as_fases():
    hep_intra = med(1, "HEP", "18", phase=INTRA)
    eno_post = med(2, "ENO", "46", phase=POST)
    eno_sem_fase = med(3, "ENO", "46")
    hits = find_redundancies([hep_intra, eno_post, eno_sem_fase], CATALOG)
    # Na fase intra, heparina × enoxaparina sem fase: a enoxaparina (sem fase) é sugerida uma vez só
    assert [h.item.seq for h in hits] == [3]
    assert hits[0].evidence["clinical_phase"] == "INTRA_OP" and "fase intraoperatória" in hits[0].message


def test_conta_de_urologia_sem_itens_do_catalogo_nao_gera_sugestao():
    items = [AccountItem(**{**i, "performed_on": date.fromisoformat(i["performed_on"])}) for i in BASE_ITEMS]
    real_catalog = DrugCatalog([DrugInfo("98000101", "Omeprazol", "omeprazol", "IBP")])
    assert find_redundancies(items, real_catalog) == []


# --- CostEffectivenessDetector -----------------------------------------------------------------
GP = DrugCatalog(
    [
        DrugInfo("ABC", "Abciximabe 10 mg", "abciximabe", "GP", "GP_IIB_IIIA", Decimal("5000")),
        DrugInfo("TIR", "Tirofibana 12,5 mg", "tirofibana", "GP", "GP_IIB_IIIA", Decimal("650")),
        DrugInfo("EPT", "Eptifibatida 75 mg", "eptifibatida", "GP", "GP_IIB_IIIA", Decimal("900")),
        DrugInfo("X100", "Produto X", "x", "C", "GRUPO_X", Decimal("100")),
        DrugInfo("X40", "Produto X genérico", "x", "C", "GRUPO_X", Decimal("40")),
        DrugInfo("Z", "Produto Z", "z", "C", "GRUPO_Z", Decimal("80")),
        DrugInfo("Z0", "Produto Z amostra", "z", "C", "GRUPO_Z", Decimal("0")),
        DrugInfo("SEM", "Sem grupo", "s", "C", None, Decimal("9000")),
    ]
)
COST = {"ratio": 2.0, "min_saving": Decimal("300")}


def priced(
    code: str,
    unit: str,
    qty: str = "1",
    total: str | None = None,
    category: ItemCategory = ItemCategory.MEDICAMENTO,
) -> AccountItem:
    return AccountItem(
        seq=1,
        category=category,
        code=code,
        description=next((d.name for d in [GP.get(code)] if d), code),
        performed_on=D1,
        sector="Hemodinamica",
        quantity=Decimal(qty),
        unit_price=Decimal(unit),
        total=Decimal(total) if total else Decimal(unit) * Decimal(qty),
        clinical_phase=INTRA,
    )


def test_item_caro_com_alternativa_equivalente_mais_barata():
    item = priced("ABC", "5000.00")
    hits = find_cost_alternatives([item], GP, **COST)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.code == AI_COST_CODE and hit.item is item and hit.amount == Decimal("4350.00")
    ev = hit.evidence
    assert ev["alternative"]["code"] == "TIR" and ev["alternative"]["reference_price"] == "650"
    assert ev["price_ratio"] == 7.69 and ev["potential_saving"] == "4350.00"
    assert ev["history"] == {"accounts": 0, "with_alternative": 0, "sufficient": False}
    assert "R$ 5.000,00 por unidade" in hit.message and "Tirofibana 12,5 mg (tirofibana" in hit.message
    assert "referência R$ 650,00" in hit.message and "Diferença potencial: R$ 4.350,00" in hit.message
    assert "contas anteriores" not in hit.message  # sem histórico, não afirma uso


def test_historico_suficiente_entra_na_mensagem_e_na_evidencia():
    calls = []

    def usage(item, cheaper):
        calls.append((item.code, [d.code for d in cheaper]))
        return 10, 9

    hit = find_cost_alternatives([priced("ABC", "5000")], GP, **COST, usage=usage, min_samples=5)[0]
    assert calls == [("ABC", ["EPT", "TIR"])]  # só as alternativas mais baratas que o item
    assert "usada em 90% das 10 contas anteriores deste procedimento" in hit.message
    assert hit.evidence["history"] == {"accounts": 10, "with_alternative": 9, "sufficient": True}


def test_historico_insuficiente_nao_impede_a_sugestao_nem_aparece_na_mensagem():
    hits = find_cost_alternatives(
        [priced("ABC", "5000")], GP, **COST, usage=lambda i, c: (3, 3), min_samples=5
    )
    assert len(hits) == 1 and "contas anteriores" not in hits[0].message
    assert hits[0].evidence["history"] == {"accounts": 3, "with_alternative": 3, "sufficient": False}


def test_limites_de_razao_e_de_economia_minima():
    # 100 vs 40: razão 2,5, mas economia de R$ 60 numa unidade fica abaixo dos R$ 300
    assert find_cost_alternatives([priced("X100", "100")], GP, **COST) == []
    # Com 6 unidades a economia é R$ 360: sugere
    hit = find_cost_alternatives([priced("X100", "100", qty="6")], GP, **COST)[0]
    assert hit.amount == Decimal("360.00") and hit.evidence["alternative"]["code"] == "X40"
    # Razão abaixo de 2: R$ 1.000 vs eptifibatida? Não: a mais barata é a tirofibana (650) → 1,54
    assert find_cost_alternatives([priced("EPT", "1000")], GP, **COST) == []
    # Limites configuráveis
    assert find_cost_alternatives([priced("EPT", "1000")], GP, ratio=1.5, min_saving=Decimal("300"))


def test_sugestao_limitada_ao_total_cobrado_do_item():
    hit = find_cost_alternatives([priced("ABC", "5000", total="1000.00")], GP, **COST)[0]
    assert hit.amount == Decimal("1000.00") and hit.evidence["potential_saving"] == "4350.00"


def test_sem_sugestao_de_custo():
    cases = {
        "já é a alternativa mais barata": priced("TIR", "650"),
        "item sem grupo de equivalência": priced("SEM", "9000"),
        "item fora do catálogo": priced("NAO", "9000"),
        "categoria fora do escopo (taxa)": priced("ABC", "5000", category=ItemCategory.TAXA),
        "alternativa com preço de referência zero": priced("Z", "8000"),
    }
    for name, item in cases.items():
        assert find_cost_alternatives([item], GP, **COST) == [], name


def test_opme_e_material_tambem_entram():
    for category in (ItemCategory.OPME, ItemCategory.MATERIAL):
        assert find_cost_alternatives([priced("ABC", "5000", category=category)], GP, **COST)
