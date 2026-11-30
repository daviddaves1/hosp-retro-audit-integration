"""Teste de ponta a ponta contra o ambiente no ar (subida efêmera do CI ou ambiente local).

Passa pelo caminho real de produção: token emitido pelo Keycloak, gateway nginx com TLS e mTLS,
API, fila no PostgreSQL e worker. Só usa dados sintéticos e as credenciais do realm de
DESENVOLVIMENTO (lidas de infra/keycloak/realm-hospaudit.json, nunca usadas fora da máquina local).

Uso (com o ambiente no ar): uv run --locked --no-build --no-sync python infra/scripts/e2e_smoke.py
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tests.fixtures.contas import AUTHORIZATION_A, CARD_A, HOSPITAL_A, account_payload  # noqa: E402

GATEWAY = os.environ.get("E2E_GATEWAY_URL", "https://localhost:8443")
KEYCLOAK = os.environ.get("E2E_KEYCLOAK_URL", "http://localhost:8080")
CERTS = Path(os.environ.get("E2E_CERTS_DIR", ROOT / "infra" / "certs"))
REALM = json.loads((ROOT / "infra" / "keycloak" / "realm-hospaudit.json").read_text(encoding="utf-8"))
TOKEN_URL = f"{KEYCLOAK}/realms/hospaudit/protocol/openid-connect/token"

# O ambiente é local: ignora variáveis de proxy da máquina (HTTPS_PROXY etc.).
SEM_PROXY: dict[str, Any] = {"trust_env": False, "timeout": 30}

resultados: list[tuple[str, bool, str]] = []


def verifica(nome: str, ok: bool, detalhe: str = "") -> bool:
    resultados.append((nome, ok, detalhe))
    print(("OK    " if ok else "FALHA ") + nome + (f"  [{detalhe[:300]}]" if detalhe and not ok else ""))
    return ok


def tls(cliente: str | None = None) -> ssl.SSLContext:
    """Confia só na CA de desenvolvimento; com ``cliente``, apresenta o certificado daquele sistema."""
    ctx = ssl.create_default_context(cafile=str(CERTS / "ca.crt"))
    if cliente:
        ctx.load_cert_chain(CERTS / f"{cliente}.crt", CERTS / f"{cliente}.key")
    return ctx


def segredo_do_cliente(client_id: str) -> str:
    return next(c["secret"] for c in REALM["clients"] if c["clientId"] == client_id)


def senha_do_usuario(username: str) -> str:
    usuario = next(u for u in REALM["users"] if u["username"] == username)
    return next(c["value"] for c in usuario["credentials"] if c["type"] == "password")


def token_de_sistema(client_id: str) -> dict[str, str]:
    r = httpx.post(
        TOKEN_URL,
        data={"grant_type": "client_credentials"},
        auth=(client_id, segredo_do_cliente(client_id)),
        **SEM_PROXY,
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def token_de_pessoa(username: str) -> dict[str, str]:
    r = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "password",
            "client_id": "hospaudit-cli",
            "username": username,
            "password": senha_do_usuario(username),
        },
        **SEM_PROXY,
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def espera(nome: str, condicao: Callable[[], bool], limite_s: float, intervalo_s: float = 2.0) -> bool:
    fim = time.monotonic() + limite_s
    while time.monotonic() < fim:
        try:
            if condicao():
                return verifica(nome, True)
        except httpx.HTTPError:
            pass
        time.sleep(intervalo_s)
    return verifica(nome, False, f"não respondeu em {limite_s:.0f}s")


def resumo_no_github() -> None:
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if not destino:
        return
    linhas = ["### Subida da aplicação — teste de ponta a ponta", ""]
    linhas += ["| Verificação | Resultado |", "|---|---|"]
    linhas += [f"| {nome} | {'✅' if ok else '❌'} |" for nome, ok, _ in resultados]
    with open(destino, "a", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


def executa() -> int:
    publico = httpx.Client(base_url=GATEWAY, verify=tls(), **SEM_PROXY)
    hospital = httpx.Client(base_url=GATEWAY, verify=tls("hosp-a"), **SEM_PROXY)
    operadora = httpx.Client(base_url=GATEWAY, verify=tls("sgu"), **SEM_PROXY)

    descoberta = f"{KEYCLOAK}/realms/hospaudit/.well-known/openid-configuration"
    if not espera(
        "Keycloak no ar (realm hospaudit)", lambda: httpx.get(descoberta, **SEM_PROXY).status_code == 200, 300
    ):
        return 1
    if not espera(
        "API no ar pelo gateway TLS, com banco (/health/ready)",
        lambda: publico.get("/health/ready").status_code == 200,
        180,
    ):
        return 1

    h_hospital = token_de_sistema("hospital-a")
    h_operadora = token_de_sistema("sgu-integracao")
    h_gestor = token_de_pessoa("gestor1")
    h_auditor = token_de_pessoa("auditor1")
    verifica("Keycloak emite tokens (hospital, operadora, gestor e auditor)", True)

    r = publico.post("/api/v1/accounts", json=account_payload("SEM-CERT"), headers=h_hospital)
    verifica("Rota de sistema sem certificado de cliente → 403 no gateway", r.status_code == 403, r.text)
    r = publico.get("/api/v1/audit/queue")
    verifica("Chamada sem token → 401", r.status_code == 401, r.text)

    prestador = {"code": HOSPITAL_A, "name": "Hospital A"}
    r = publico.post("/api/v1/admin/hospitals", json=prestador, headers=h_gestor)
    verifica("Gestor cadastra o prestador", r.status_code in (201, 409), r.text)
    cartoes = {"cards": [{"card_number": CARD_A, "contract_code": "PLANO-DEMO-LOCAL"}]}
    r = operadora.put("/api/v1/operadora/cards", json=cartoes, headers=h_operadora)
    verifica("Operadora envia carteirinhas (mTLS)", r.status_code == 200, r.text)
    r = operadora.put("/api/v1/operadora/authorizations", json=AUTHORIZATION_A, headers=h_operadora)
    verifica("Operadora envia a guia autorizada (mTLS)", r.status_code == 200, r.text)

    conta = account_payload(f"CONTA-E2E-{uuid.uuid4().hex[:8]}")
    r = hospital.post("/api/v1/accounts", json=conta, headers=h_hospital)
    if not verifica("Hospital envia a conta fechada (mTLS) → 202", r.status_code == 202, r.text):
        return 1
    account_id = r.json()["account_id"]

    estado: dict[str, Any] = {}

    def pre_auditada() -> bool:
        estado.update(hospital.get(f"/api/v1/provider/accounts/{account_id}", headers=h_hospital).json())
        return estado.get("status") not in (None, "RECEIVED")

    espera("Worker processa a fila (pré-auditoria)", pre_auditada, 120, 1.0)
    verifica(
        "Conta vai para a fila do auditor (PENDING_REVIEW)",
        estado.get("status") == "PENDING_REVIEW",
        str(estado.get("status")),
    )

    r = publico.get("/api/v1/audit/queue", headers=h_auditor)
    na_fila = r.status_code == 200 and any(e["account_id"] == account_id for e in r.json())
    verifica("Auditor vê a conta na fila priorizada", na_fila, r.text)

    r = publico.get("/api/v1/admin/audit-log/verify", headers=h_gestor)
    integra = r.status_code == 200 and r.json().get("valid") is True
    verifica("Trilha de auditoria íntegra (HMAC)", integra, r.text)
    return 0


def main() -> int:
    try:
        codigo = executa()
    finally:
        resumo_no_github()
    falhas = [nome for nome, ok, _ in resultados if not ok]
    print(f"\n{len(resultados) - len(falhas)}/{len(resultados)} verificações passaram")
    return 1 if falhas or codigo else 0


if __name__ == "__main__":
    sys.exit(main())
