"""Tempos médios dos indicadores: a conversão de segundos para dias não pode perder minutos."""

from __future__ import annotations

from decimal import Decimal

import pytest

from hospaudit.analytics.service import seconds_to_days


def test_etapa_de_minutos_nao_vira_zero_dia() -> None:
    # 3 minutos: com 2 casas virava 0,0 e a tela mostrava "0 dias"
    assert seconds_to_days(180) == pytest.approx(180 / 86400, abs=1e-6)
    assert seconds_to_days(180) != 0


def test_dias_e_horas_exatos() -> None:
    # 23 dias, 1 h e 26 min: com 2 casas virava 23,06
    segundos = 23 * 86400 + 1 * 3600 + 26 * 60
    dias = seconds_to_days(Decimal(segundos))
    assert dias is not None
    assert round(dias * 1440) == 23 * 1440 + 60 + 26


def test_sem_contas_no_periodo() -> None:
    assert seconds_to_days(None) is None
