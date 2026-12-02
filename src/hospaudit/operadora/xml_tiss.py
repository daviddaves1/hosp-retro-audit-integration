"""Leitura segura do XML TISS enviado pelo hospital à operadora (RF18).

Usa ``defusedxml``: DTD, entidades externas e "billion laughs" são recusados (proteção contra XXE).
Lê só o subconjunto necessário para a conferência, sem depender de namespace/versão do schema:
número da guia, código do prestador, e (código, quantidade, valor) de procedimentos e despesas.

Validação completa contra o XSD oficial da ANS fica como evolução (ver docs/architecture).
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

# Só o tipo Element vem da stdlib; todo parsing usa defusedxml.
from xml.etree.ElementTree import Element  # nosec B405

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException


class TissXmlError(ValueError):
    pass


@dataclass
class TissGuide:
    guide_number: str
    provider_code: str
    total_general: Decimal | None
    values_by_code: dict[str, Decimal] = field(default_factory=dict)
    quantities_by_code: dict[str, Decimal] = field(default_factory=dict)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _find_text(root: Element, name: str) -> str | None:
    for el in root.iter():
        if _local(el.tag) == name and el.text and el.text.strip():
            return el.text.strip()
    return None


def _dec(text: str | None, what: str) -> Decimal:
    try:
        value = Decimal((text or "").strip())
    except InvalidOperation as exc:
        raise TissXmlError(f"valor inválido em {what}") from exc
    if not value.is_finite() or value < 0:
        raise TissXmlError(f"valor inválido em {what}")
    return value


def parse_guide(xml_bytes: bytes) -> TissGuide:
    """Lê guia, prestador, total geral e (código → valor, quantidade) dos itens do XML TISS."""
    root = _parse_safely(xml_bytes)
    guide = _single_guide_number(root)
    provider = _find_text(root, "codigoPrestadorNaOperadora")
    if not guide or not provider:
        raise TissXmlError("numeroGuiaPrestador e codigoPrestadorNaOperadora são obrigatórios")

    values: dict[str, Decimal] = defaultdict(Decimal)
    quantities: dict[str, Decimal] = defaultdict(Decimal)
    for el in root.iter():
        children = {_local(c.tag): c for c in el}
        code = _item_code(children)
        if code is None:
            continue
        values[code] += _dec(children["valorTotal"].text, f"valorTotal de {code}")
        qty_el = children.get("quantidadeExecutada")
        quantities[code] += _dec(qty_el.text if qty_el is not None else "1", f"quantidade de {code}")

    total_text = _find_text(root, "valorTotalGeral")
    return TissGuide(
        guide_number=guide,
        provider_code=provider,
        total_general=_dec(total_text, "valorTotalGeral") if total_text else None,
        values_by_code=dict(values),
        quantities_by_code=dict(quantities),
    )


def _parse_safely(xml_bytes: bytes) -> Element:
    """defusedxml com DTD e entidades proibidos (XXE, billion laughs)."""
    try:
        return SafeET.fromstring(xml_bytes, forbid_dtd=True, forbid_entities=True, forbid_external=True)
    except DefusedXmlException as exc:
        raise TissXmlError("XML com construções proibidas (DTD/entidades)") from exc
    except SafeET.ParseError as exc:
        raise TissXmlError("XML malformado") from exc


def _single_guide_number(root: Element) -> str | None:
    guides = {
        (el.text or "").strip() for el in root.iter() if _local(el.tag) == "numeroGuiaPrestador" and el.text
    }
    if len(guides) > 1:
        raise TissXmlError("envie uma guia por conferência (o lote tem mais de um numeroGuiaPrestador)")
    return next(iter(guides), None)


def _item_code(children: dict[str, Element]) -> str | None:
    """Código do item se o elemento é um item com valor; ``None`` se não é item.

    Aceita os dois formatos do TISS: ``<codigoProcedimento>`` direto (despesas e
    servicosExecutados) ou dentro de ``<procedimento>`` (procedimentoExecutado).
    """
    if "valorTotal" not in children:
        return None
    if "codigoProcedimento" in children:
        code = (children["codigoProcedimento"].text or "").strip()
    elif "procedimento" in children:
        code = _find_text(children["procedimento"], "codigoProcedimento") or ""
    else:
        return None
    if not code:
        raise TissXmlError("codigoProcedimento vazio")
    return code
