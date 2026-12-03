"""Detectores da IA da pré-auditoria (S2-IA) sobre itens em memória, sem banco."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from hospaudit.domain.enums import ClinicalPhase, ItemCategory
from hospaudit.domain.models import AccountItem
from hospaudit.rules_engine.anomaly import (
    AI_COST_CODE,
    AI_PHASE_CODE,
    AI_REDUNDANCY_CODE,
    CompositeAnomalyDetector,
    CostEffectivenessDetector,
    PhaseHistory,
    PhaseOutlierDetector,
    QuantityOutlierDetector,
    TherapeuticRedundancyDetector,
    brl,
    find_cost_alternatives,
    find_phase_outliers,
    find_redundancies,
)
from hospaudit.rules_engine.drug_catalog import DrugCatalog, DrugInfo
from hospaudit.rules_engine.kinds import Hit
from tests.fixtures.contas import BASE_ITEMS

D1, D2 = date(2026, 10, 10), date(2026, 10, 11)
PRE, INTRA, POST = ClinicalPhase.PRE_OP, ClinicalPhase.INTRA_OP, ClinicalPhase.POST_OP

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


# --- PhaseOutlierDetector ----------------------------------------------------------------------
PH = DrugCatalog(
    [
        DrugInfo("PROT", "Protamina", "protamina", "REVERSOR", expected_phases=frozenset({INTRA})),
        DrugInfo("ENO", "Enoxaparina", "enoxaparina", "ANTICOAG", expected_phases=frozenset({PRE, POST})),
        DrugInfo("CEF", "Cefazolina", "cefazolina", "ATB"),  # sem fase esperada: qualquer fase
    ]
)
PHASE = {"procedure": "P1", "min_samples": 5, "rare_share": 0.1, "mad_k": 3.5, "min_factor": 1.5}
NO_HISTORY = PhaseHistory()


def hist(*accounts: list[tuple[str, ClinicalPhase, str]]) -> PhaseHistory:
    return PhaseHistory(tuple(tuple((c, p, Decimal(t)) for c, p, t in acc) for acc in accounts))


def test_item_fora_da_fase_esperada_pelo_catalogo_sem_historico():
    a, b = med(1, "PROT", "35.00", phase=POST), med(2, "PROT", "35.00", phase=POST, day=D2)
    hits = find_phase_outliers([a, b], PH, NO_HISTORY, **PHASE)
    assert len(hits) == 1  # mesmo código na mesma fase: uma sugestão com o valor somado
    hit = hits[0]
    assert hit.code == AI_PHASE_CODE and hit.item is a and hit.amount == Decimal("70.00")
    assert hit.evidence["check"] == "EXPECTED_PHASE" and hit.evidence["expected_phases"] == ["INTRA_OP"]
    assert [i["seq"] for i in hit.evidence["items"]] == [1, 2] and hit.evidence["total"] == "70.00"
    assert "fase pós-operatória" in hit.message and "espera na fase intraoperatória" in hit.message
    assert "R$ 70,00" in hit.message
    enox = find_phase_outliers([med(3, "ENO", "46", phase=INTRA)], PH, NO_HISTORY, **PHASE)[0]
    assert "espera na fase pré-operatória ou pós-operatória" in enox.message


def test_sem_sugestao_de_fase():
    cases = {
        "na fase esperada": med(1, "PROT", "35", phase=INTRA),
        "fase desconhecida": med(1, "PROT", "35"),
        "catálogo sem fase esperada": med(1, "CEF", "11", phase=POST),
        "fora do catálogo e sem histórico": med(1, "NAO", "999", phase=PRE),
        "categoria fora do escopo": med(1, "PROT", "35", phase=POST, category=ItemCategory.TAXA),
    }
    for name, item in cases.items():
        assert find_phase_outliers([item], PH, NO_HISTORY, **PHASE) == [], name


def _cef_history(in_post: int, total: int = 10) -> PhaseHistory:
    return hist(
        *([("CEF", INTRA, "11")] for _ in range(total - in_post)),
        *([("CEF", INTRA, "11"), ("CEF", POST, "11")] for _ in range(in_post)),
    )


def test_item_raro_na_fase_pelo_historico_do_procedimento():
    item = med(1, "CEF", "11", phase=POST)
    hit = find_phase_outliers([item], PH, _cef_history(in_post=1), **PHASE)[0]
    assert hit.evidence["check"] == "RARE_IN_PHASE" and hit.amount == Decimal("11.00")
    assert hit.evidence["history"] == {
        "accounts_with_item": 10,
        "accounts_in_phase": 1,
        "per_phase": {"INTRA_OP": 10, "POST_OP": 1},
        "share": 0.1,
    }
    assert "em 1 de 10 contas anteriores do procedimento P1" in hit.message
    assert "(10%); o usual é a fase intraoperatória" in hit.message
    # Acima da fatia rara (2 de 10) não sugere; com menos contas que a amostra mínima também não
    assert find_phase_outliers([item], PH, _cef_history(in_post=2), **PHASE) == []
    assert find_phase_outliers([item], PH, _cef_history(in_post=0, total=4), **PHASE) == []


def test_fora_da_fase_esperada_prevalece_sobre_item_raro():
    history = hist(*([("PROT", INTRA, "35")] for _ in range(10)))
    hits = find_phase_outliers([med(1, "PROT", "35", phase=POST)], PH, history, **PHASE)
    assert [h.evidence["check"] for h in hits] == ["EXPECTED_PHASE"]


def test_historico_zera_a_fase_que_a_conta_nao_teve():
    history = hist([("A", INTRA, "10"), ("B", INTRA, "5")], [("A", POST, "7")])
    assert history.size == 2
    assert history.phase_totals(INTRA) == [Decimal("15"), Decimal("0")]
    assert history.code_phases("A") == (2, {INTRA: 1, POST: 1})


def _intra_history(*totals: str) -> PhaseHistory:
    return hist(*([("CEF", INTRA, t)] for t in totals))


def test_custo_da_fase_acima_do_usual_vira_sugestao_da_conta():
    history = _intra_history("1000", "1100", "900", "1000", "1050", "950")  # mediana 1000, MAD 50
    items = [med(1, "CEF", "1200", phase=INTRA), med(2, "X1", "800", phase=INTRA)]
    hits = find_phase_outliers(items, PH, history, **PHASE)
    assert len(hits) == 1
    hit = hits[0]
    assert hit.item is None and hit.amount == Decimal("500.00")  # 2.000 - limite de 1,5 × mediana
    ev = hit.evidence
    assert (ev["check"], ev["clinical_phase"], ev["samples"]) == ("PHASE_COST", "INTRA_OP", 6)
    assert (ev["median"], ev["mad"], ev["threshold"], ev["account_total"]) == (
        "1000.00",
        "50.00",
        "1500.00",
        "2000.00",
    )
    assert [i["seq"] for i in ev["top_items"]] == [1, 2]
    assert "custo da fase intraoperatória (R$ 2.000,00" in hit.message
    assert "mediana R$ 1.000,00, limite R$ 1.500,00, em 6 contas" in hit.message
    assert "Maiores itens: CEF (R$ 1.200,00); X1 (R$ 800,00)" in hit.message
    assert find_phase_outliers([med(1, "CEF", "1500", phase=INTRA)], PH, history, **PHASE) == []


def test_custo_da_fase_usa_mad_quando_o_historico_varia_muito():
    history = _intra_history("500", "1000", "1500", "1000", "2000", "1000")  # mediana 1000, MAD 250
    # limite = 1000 + 3,5 × 1,4826 × 250 = 2.297,28 (acima de 1,5 × mediana)
    hit = find_phase_outliers([med(1, "CEF", "2300", phase=INTRA)], PH, history, **PHASE)[0]
    assert hit.evidence["threshold"] == "2297.28" and hit.amount == Decimal("2.72")
    assert find_phase_outliers([med(1, "CEF", "2297", phase=INTRA)], PH, history, **PHASE) == []


def test_custo_da_fase_exige_amostra_minima_e_fase_usual():
    few = _intra_history("1000", "1000", "1000", "1000")
    assert find_phase_outliers([med(1, "CEF", "9000", phase=INTRA)], PH, few, **PHASE) == []
    # Fase normalmente vazia (mediana zero): não há custo usual para comparar
    usual = _intra_history("1000", "1000", "1000", "1000", "1000")
    assert find_phase_outliers([med(1, "NOVO", "9000", phase=PRE)], PH, usual, **PHASE) == []


# --- CompositeAnomalyDetector ------------------------------------------------------------------
class _Fixed:
    def __init__(self, *messages: str) -> None:
        self.messages = messages
        self.calls: list[tuple[object, object]] = []

    def suggest(self, session, ctx):
        self.calls.append((session, ctx))
        return [Hit(m, Decimal("1"), None, {}, code=m) for m in self.messages]


def test_composto_roda_todos_os_detectores_em_ordem_e_junta_as_sugestoes():
    first, empty, last = _Fixed("A", "B"), _Fixed(), _Fixed("C")
    hits = CompositeAnomalyDetector([first, empty, last]).suggest("sessão", "contexto")
    assert [h.code for h in hits] == ["A", "B", "C"]
    assert first.calls == empty.calls == last.calls == [("sessão", "contexto")]
    assert CompositeAnomalyDetector([]).suggest(None, None) == []


def test_composto_padrao_tem_os_quatro_detectores():
    detectors = CompositeAnomalyDetector.from_settings().detectors
    assert [type(d) for d in detectors] == [
        QuantityOutlierDetector,
        TherapeuticRedundancyDetector,
        CostEffectivenessDetector,
        PhaseOutlierDetector,
    ]
