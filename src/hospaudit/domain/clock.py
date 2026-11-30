"""Datas de negócio no fuso da operação (America/Sao_Paulo).

O banco guarda instantes em UTC. Toda regra que compara "o dia" (data do item × entrada/alta,
validade da guia, prazo de pagamento) precisa usar a data LOCAL: uma entrada às 22h30 de Brasília
já é o dia seguinte em UTC.
"""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

LOCAL_TZ = ZoneInfo("America/Sao_Paulo")


def local_date(moment: datetime) -> date:
    return moment.astimezone(LOCAL_TZ).date()


def local(moment: datetime) -> datetime:
    return moment.astimezone(LOCAL_TZ)
