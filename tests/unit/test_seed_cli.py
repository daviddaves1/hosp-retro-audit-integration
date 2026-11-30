"""Validação do caminho do catálogo na carga inicial (CLI de administração)."""

from pathlib import Path

import pytest

from hospaudit.seed import _catalog_path

CATALOG = Path(__file__).resolve().parents[2] / "infra" / "seed" / "catalogo-inicial.json"


def test_aceita_catalogo_json_existente():
    assert _catalog_path(str(CATALOG)) == CATALOG


@pytest.mark.parametrize("raw", ["/etc/passwd", "nao-existe.json", str(CATALOG.parent)])
def test_recusa_arquivo_que_nao_e_catalogo(raw):
    with pytest.raises(SystemExit):
        _catalog_path(raw)
