"""Adaptador Tasy (duas versões → mesmo modelo canônico) e leitura segura do XML TISS."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from hospaudit.adapters import tasy  # noqa: F401
from hospaudit.adapters.base import AdapterError, get_adapter
from hospaudit.domain.enums import AccountStatus, ItemCategory
from hospaudit.domain.state import InvalidTransition, ensure_transition
from hospaudit.ingestion.schemas import AccountIn
from hospaudit.operadora.xml_tiss import TissXmlError, parse_guide
from tests.fixtures.contas import account_payload

TASY_2021 = {
    "nr_conta": "CONTA-T-1",
    "nr_guia": "G-TESTE-0001",
    "cd_carteirinha": "9000 0000 0000 0001",
    "nr_prontuario": "PRONT-1",
    "dt_entrada": "2026-10-07T12:54:22",
    "dt_saida": "2026-10-08T09:05:56",
    "dt_fechamento": "2026-10-23T16:05:24",
    "ie_tipo_atendimento": "1",
    "ds_acomodacao": "Enfermaria",
    "cd_procedimento_principal": "31102379",
    "cd_cid_principal": "N20",
    "vl_total_geral": 1140.52,
    "honorarios": [
        {
            "dt": "2026-10-07",
            "cd_procedimento": "31102379",
            "ds_procedimento": "Ureterorrenolitotripsia",
            "ds_funcao": "CIRURGIAO",
            "nr_crm": "CRM-1",
            "ie_via": "U",
            "qt": 1,
            "vl_medico": 1088.81,
        }
    ],
    "opme": [
        {
            "dt": "2026-10-07",
            "cd_material": "57401",
            "ds_material": "KIT",
            "qt": 1,
            "vl_unitario": 1000,
            "vl_total": 1000,
        }
    ],
    "diarias": [
        {"dt": "2026-10-07", "cd_item": "60000635", "ds_item": "Diaria", "qt": 1, "vl_total": 140.52}
    ],
}

TASY_2018 = {
    **{k: v for k, v in TASY_2021.items() if k not in ("cd_carteirinha", "dt_fechamento")},
    "nr_carteira": "9000 0000 0000 0001",
    "dt_entrada": "07/10/2026 12:54:22",
    "dt_saida": "08/10/2026 09:05:56",
    "dt_conta": "23/10/2026 16:05:24",
    "vl_total_geral": "1.140,52",
    "honorarios": [
        {
            "dt": "07/10/2026",
            "cd_procedimento": "31102379",
            "ds_procedimento": "Ureterorrenolitotripsia",
            "ds_funcao": "CIRURGIAO",
            "nr_crm": "CRM-1",
            "ie_via": "U",
            "qt": "1",
            "vl_medico": "1.088,81",
        }
    ],
    "opme": [
        {
            "dt": "07/10/2026",
            "cd_material": "57401",
            "ds_material": "KIT",
            "qt": "1",
            "vl_unitario": "1.000,00",
            "vl_total": "1.000,00",
        }
    ],
    "diarias": [
        {"dt": "07/10/2026", "cd_item": "60000635", "ds_item": "Diaria", "qt": "1", "vl_total": "140,52"}
    ],
}


def test_tasy_2018_e_2021_geram_o_mesmo_modelo():
    adapter = get_adapter("tasy")
    a = adapter.to_canonical(TASY_2021, "2021")
    b = adapter.to_canonical(TASY_2018, "2018")
    assert a.model_dump() == b.model_dump()
    assert a.admission_at.utcoffset().total_seconds() == -3 * 3600
    assert [i.category for i in a.items] == [ItemCategory.HONORARIO, ItemCategory.OPME, ItemCategory.DIARIA]
    assert a.items[0].effective_counts_in_total is False
    assert a.declared_total == Decimal("1140.52")


def test_tasy_campo_ausente_e_versao_desconhecida():
    adapter = get_adapter("tasy")
    with pytest.raises(AdapterError, match="nr_guia"):
        adapter.to_canonical({k: v for k, v in TASY_2021.items() if k != "nr_guia"}, "2021")
    with pytest.raises(AdapterError, match="versão"):
        adapter.to_canonical(TASY_2021, "2030")
    with pytest.raises(AdapterError, match="sem adaptador"):
        get_adapter("sistema-x")


def test_modelo_canonico_rejeita_dados_pessoais_extras():
    payload = account_payload()
    payload["patient_name"] = "Fulano de Tal"
    with pytest.raises(ValidationError, match="Extra inputs"):
        AccountIn.model_validate(payload)


def test_modelo_canonico_exige_fuso_e_datas_coerentes():
    with pytest.raises(ValidationError):
        AccountIn.model_validate(account_payload(admission_at="2026-10-07T12:54:22"))
    with pytest.raises(ValidationError, match="discharge_at"):
        AccountIn.model_validate(account_payload(discharge_at="2026-10-06T00:00:00-03:00"))


XML_OK = b"""<?xml version="1.0" encoding="UTF-8"?>
<ans:mensagemTISS xmlns:ans="http://www.ans.gov.br/padroes/tiss/schemas">
 <ans:prestadorParaOperadora><ans:loteGuias><ans:guiasTISS><ans:guiaResumoInternacao>
  <ans:cabecalhoGuia><ans:numeroGuiaPrestador>G-1</ans:numeroGuiaPrestador></ans:cabecalhoGuia>
  <ans:contratadoExecutante><ans:codigoPrestadorNaOperadora>HOSP-A</ans:codigoPrestadorNaOperadora></ans:contratadoExecutante>
  <ans:procedimentosExecutados><ans:procedimentoExecutado>
    <ans:procedimento><ans:codigoTabela>22</ans:codigoTabela><ans:codigoProcedimento>31102379</ans:codigoProcedimento></ans:procedimento>
    <ans:quantidadeExecutada>1</ans:quantidadeExecutada><ans:valorTotal>0.00</ans:valorTotal>
  </ans:procedimentoExecutado></ans:procedimentosExecutados>
  <ans:outrasDespesas><ans:despesa><ans:servicosExecutados>
    <ans:codigoProcedimento>78200253</ans:codigoProcedimento><ans:quantidadeExecutada>2</ans:quantidadeExecutada>
    <ans:valorTotal>3.48</ans:valorTotal></ans:servicosExecutados></ans:despesa>
   <ans:despesa><ans:servicosExecutados>
    <ans:codigoProcedimento>78200253</ans:codigoProcedimento><ans:quantidadeExecutada>2</ans:quantidadeExecutada>
    <ans:valorTotal>3.48</ans:valorTotal></ans:servicosExecutados></ans:despesa></ans:outrasDespesas>
  <ans:valorTotal><ans:valorTotalGeral>6.96</ans:valorTotalGeral></ans:valorTotal>
 </ans:guiaResumoInternacao></ans:guiasTISS></ans:loteGuias></ans:prestadorParaOperadora>
</ans:mensagemTISS>"""


def test_xml_tiss_extrai_guia_e_valores():
    guide = parse_guide(XML_OK)
    assert (guide.guide_number, guide.provider_code) == ("G-1", "HOSP-A")
    assert guide.values_by_code == {"31102379": Decimal("0.00"), "78200253": Decimal("6.96")}
    assert guide.total_general == Decimal("6.96")


def test_xml_com_entidade_externa_e_recusado():
    xxe = b"""<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e SYSTEM "file:///etc/passwd">]>
    <x><numeroGuiaPrestador>&e;</numeroGuiaPrestador></x>"""
    with pytest.raises(TissXmlError, match="proibidas"):
        parse_guide(xxe)


def test_xml_malformado_e_sem_guia():
    with pytest.raises(TissXmlError, match="malformado"):
        parse_guide(b"<a><b></a>")
    with pytest.raises(TissXmlError, match="obrigatórios"):
        parse_guide(b"<a><valorTotalGeral>1</valorTotalGeral></a>")


def test_maquina_de_estados():
    ensure_transition(AccountStatus.RECEIVED, AccountStatus.PENDING_REVIEW)
    with pytest.raises(InvalidTransition):
        ensure_transition(AccountStatus.PAID, AccountStatus.RECEIVED)
    with pytest.raises(InvalidTransition):
        ensure_transition(AccountStatus.PENDING_REVIEW, AccountStatus.PAID)


def test_xml_recusa_valor_nao_finito_e_lote_com_varias_guias():
    nan = XML_OK.replace(b"<ans:valorTotal>3.48</ans:valorTotal>", b"<ans:valorTotal>NaN</ans:valorTotal>", 1)
    with pytest.raises(TissXmlError, match="valor inválido"):
        parse_guide(nan)
    two = XML_OK.replace(
        b"</ans:guiaResumoInternacao>",
        b"</ans:guiaResumoInternacao><ans:guiaResumoInternacao><ans:numeroGuiaPrestador>G-2"
        b"</ans:numeroGuiaPrestador></ans:guiaResumoInternacao>",
    )
    with pytest.raises(TissXmlError, match="uma guia"):
        parse_guide(two)


def test_xml_soma_quantidades_e_recusa_codigo_vazio_nos_dois_formatos():
    """Testes de caracterização escritos antes da refatoração do parse_guide (rede de segurança)."""
    guide = parse_guide(XML_OK)
    assert guide.quantities_by_code == {"31102379": Decimal("1"), "78200253": Decimal("4")}
    sem_quantidade = XML_OK.replace(b"<ans:quantidadeExecutada>1</ans:quantidadeExecutada>", b"")
    assert parse_guide(sem_quantidade).quantities_by_code["31102379"] == Decimal("1")  # padrão: 1
    direto = XML_OK.replace(
        b"<ans:codigoProcedimento>78200253</ans:codigoProcedimento>",
        b"<ans:codigoProcedimento> </ans:codigoProcedimento>",
        1,
    )
    aninhado = XML_OK.replace(
        b"<ans:codigoProcedimento>31102379</ans:codigoProcedimento>",
        b"<ans:codigoProcedimento></ans:codigoProcedimento>",
    )
    for xml in (direto, aninhado):
        with pytest.raises(TissXmlError, match="codigoProcedimento vazio"):
            parse_guide(xml)
