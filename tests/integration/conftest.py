from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from tests.fixtures.contas import AUTHORIZATION_A, CARD_A, HOSPITAL_A, HOSPITAL_B

pytestmark = pytest.mark.integration
CATALOG = Path(__file__).resolve().parents[2] / "infra" / "seed" / "catalogo-inicial.json"


class Actors:
    def __init__(self, make_token: Callable[..., str]) -> None:
        self.gestor = {"Authorization": f"Bearer {make_token('GESTOR', username='gestor1')}"}
        self.auditor = {"Authorization": f"Bearer {make_token('AUDITOR', username='auditor1')}"}
        self.auditor2 = {"Authorization": f"Bearer {make_token('AUDITOR', username='auditor2')}"}
        self.hospital_a = {
            "Authorization": f"Bearer {make_token('HOSPITAL', hospital_code=HOSPITAL_A, azp='hospital-a')}"
        }
        self.hospital_b = {
            "Authorization": f"Bearer {make_token('HOSPITAL', hospital_code=HOSPITAL_B, azp='hospital-b')}"
        }
        self.operadora = {"Authorization": f"Bearer {make_token('OPERADORA', azp='sgu-integracao')}"}
        # Faturistas (pessoas) entram pela interface web: azp = client público hospaudit-web.
        self.faturista_a = {
            "Authorization": "Bearer "
            + make_token("HOSPITAL", hospital_code=HOSPITAL_A, azp="hospaudit-web", username="faturista1")
        }
        self.faturista_b = {
            "Authorization": "Bearer "
            + make_token("HOSPITAL", hospital_code=HOSPITAL_B, azp="hospaudit-web", username="faturista2")
        }


@pytest.fixture
def actors(make_token: Callable[..., str]) -> Actors:
    return Actors(make_token)


@pytest.fixture
def platform(client: Any, actors: Actors) -> dict[str, Any]:
    """Plataforma pronta: catálogo de regras, dois hospitais, contrato, carteirinha e guia."""
    from hospaudit.db import get_sessionmaker
    from hospaudit.seed import load

    with get_sessionmaker()() as s, s.begin():
        load(s, json.loads(CATALOG.read_text(encoding="utf-8")))
    secrets = {}
    for code in (HOSPITAL_A, HOSPITAL_B):
        r = client.post(
            "/api/v1/admin/hospitals", json={"code": code, "name": f"Hospital {code}"}, headers=actors.gestor
        )
        assert r.status_code == 201, r.text
        secrets[code] = r.json()["webhook_secret"]
    r = client.put(
        "/api/v1/operadora/cards",
        json={"cards": [{"card_number": CARD_A, "contract_code": "PLANO-DEMO-LOCAL"}]},
        headers=actors.operadora,
    )
    assert r.status_code == 200, r.text
    r = client.put("/api/v1/operadora/authorizations", json=AUTHORIZATION_A, headers=actors.operadora)
    assert r.status_code == 200, r.text
    return {"secrets": secrets}


def run_worker() -> int:
    from hospaudit.queue.worker import drain

    return drain()
