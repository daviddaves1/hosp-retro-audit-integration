"""Métricas Prometheus (Golden Signals): latência, tráfego, erros e saturação da fila."""

from __future__ import annotations

import uuid

import pytest
from prometheus_client import REGISTRY
from prometheus_client.parser import text_string_to_metric_families

from tests.fixtures.contas import account_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration


def _samples(client) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    r = client.get("/metrics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/plain")
    return {
        (s.name, tuple(sorted(s.labels.items()))): s.value
        for family in text_string_to_metric_families(r.text)
        for s in family.samples
    }


def _requests(method: str, route: str, status: str) -> float:
    value = REGISTRY.get_sample_value(
        "hospaudit_http_requests_total", {"method": method, "route": route, "status": status}
    )
    return value or 0.0


def test_trafego_erros_e_latencia_por_template_de_rota(client, actors):
    rota = "/api/v1/provider/accounts/{account_id}"
    antes_401 = _requests("GET", "/api/v1/audit/queue", "401")
    antes_404 = _requests("GET", rota, "404")

    assert client.get("/api/v1/audit/queue").status_code == 401
    account_id = uuid.uuid4()
    assert client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).status_code == 404
    assert client.get("/nao-existe").status_code == 404

    assert _requests("GET", "/api/v1/audit/queue", "401") == antes_401 + 1
    # O rótulo usa o template da rota: o id da conta não vira série nem aparece nas métricas.
    assert _requests("GET", rota, "404") == antes_404 + 1
    assert _requests("GET", "<sem-rota>", "404") >= 1
    texto = client.get("/metrics").text
    assert str(account_id) not in texto
    assert "hospaudit_http_request_duration_seconds_bucket" in texto
    # A própria coleta não entra na conta (evita que o Prometheus infle o tráfego).
    assert 'route="/metrics"' not in texto


def test_saturacao_da_fila_e_resultado_do_worker(client, actors, platform):
    sucesso_antes = (
        REGISTRY.get_sample_value("hospaudit_worker_jobs_total", {"kind": "PRE_AUDIT", "outcome": "success"})
        or 0.0
    )
    r = client.post("/api/v1/accounts", json=account_payload("CONTA-METRICAS"), headers=actors.hospital_a)
    assert r.status_code == 202, r.text

    antes = _samples(client)
    assert antes[("hospaudit_queue_jobs", (("status", "PENDING"),))] >= 1
    assert antes[("hospaudit_queue_oldest_ready_seconds", ())] >= 0
    assert antes[("hospaudit_queue_scrape_ok", ())] == 1

    run_worker()

    depois = _samples(client)
    assert depois[("hospaudit_queue_jobs", (("status", "PENDING"),))] == 0
    assert depois[("hospaudit_queue_oldest_ready_seconds", ())] == 0
    assert (
        REGISTRY.get_sample_value("hospaudit_worker_jobs_total", {"kind": "PRE_AUDIT", "outcome": "success"})
        == sucesso_antes + 1
    )
    assert (
        REGISTRY.get_sample_value("hospaudit_worker_job_duration_seconds_count", {"kind": "PRE_AUDIT"}) or 0
    ) >= 1


def test_coleta_continua_quando_o_banco_falha(client, monkeypatch):
    from hospaudit.observability.metrics import QueueCollector

    def falha(self):
        raise RuntimeError("banco fora do ar")

    monkeypatch.setattr(QueueCollector, "_read", falha)
    amostras = _samples(client)
    assert amostras[("hospaudit_queue_scrape_ok", ())] == 0
    assert not any(nome == "hospaudit_queue_jobs" for nome, _ in amostras)


def test_metricas_podem_ser_desligadas(db):
    from fastapi.testclient import TestClient

    from hospaudit.config import get_settings
    from hospaudit.main import create_app

    app = create_app(get_settings().model_copy(update={"metrics_enabled": False}))
    with TestClient(app) as c:
        assert c.get("/metrics").status_code == 404
