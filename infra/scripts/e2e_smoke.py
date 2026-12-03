"""Teste de ponta a ponta contra o ambiente no ar (subida efêmera do CI ou ambiente local).

Passa pelo caminho real de produção: token emitido pelo Keycloak, gateway nginx com TLS e mTLS,
API, fila no PostgreSQL e worker. No fim, confere a observabilidade: Prometheus coletando os
Golden Signals da API e do worker e o painel provisionado no Grafana.

Só usa dados sintéticos e as credenciais do realm de DESENVOLVIMENTO (lidas de
infra/keycloak/realm-hospaudit.json, nunca usadas fora da máquina local).

Uso (com o ambiente no ar): uv run --locked --no-build --no-sync python infra/scripts/e2e_smoke.py
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import os
import re
import secrets
import ssl
import sys
import time
import urllib.parse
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
OIDC = f"{KEYCLOAK}/realms/hospaudit/protocol/openid-connect"
TOKEN_URL = f"{OIDC}/token"
WEB_REDIRECT = "http://localhost:5173/callback"


def _porta_do_env(nome: str, padrao: str) -> str:
    """Porta do host definida no infra/.env (GRAFANA_PORT, PROMETHEUS_PORT), se houver."""
    arquivo = ROOT / "infra" / ".env"
    if arquivo.exists():
        for linha in arquivo.read_text(encoding="utf-8").splitlines():
            chave, _, valor = linha.partition("=")
            if chave.strip() == nome and valor.strip():
                return valor.strip()
    return padrao


PROMETHEUS = os.environ.get(
    "E2E_PROMETHEUS_URL", f"http://localhost:{_porta_do_env('PROMETHEUS_PORT', '9090')}"
)
GRAFANA = os.environ.get("E2E_GRAFANA_URL", f"http://localhost:{_porta_do_env('GRAFANA_PORT', '3000')}")
DASHBOARD_UID = "hospaudit-golden-signals"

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


def _b64url(dados: bytes) -> str:
    return base64.urlsafe_b64encode(dados).rstrip(b"=").decode()


def claims_do_token(cabecalho: dict[str, str]) -> dict[str, Any]:
    """Lê (sem validar: quem valida é a API) o corpo do JWT para conferir os claims emitidos."""
    corpo = cabecalho["Authorization"].removeprefix("Bearer ").split(".")[1]
    return dict(json.loads(base64.urlsafe_b64decode(corpo + "=" * (-len(corpo) % 4))))


def token_pkce(
    username: str, client_id: str = "hospaudit-web", redirect_uri: str = WEB_REDIRECT
) -> dict[str, str]:
    """Login de pessoa como o navegador faz: Authorization Code + PKCE S256 no formulário do Keycloak."""
    verificador = _b64url(secrets.token_bytes(32))
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid",
        "state": secrets.token_hex(8),
        "code_challenge": _b64url(hashlib.sha256(verificador.encode()).digest()),
        "code_challenge_method": "S256",
    }
    with httpx.Client(follow_redirects=False, **SEM_PROXY) as navegador:
        pagina = navegador.get(f"{OIDC}/auth", params=params)
        pagina.raise_for_status()
        acao = re.search(r'action="([^"]+)"', pagina.text)
        if acao is None:
            raise RuntimeError("formulário de login do Keycloak não encontrado")
        # O Keycloak marca os cookies da sessão de login como Secure; o navegador os aceita em
        # localhost, o httpx não os reenvia por http. Reenvia explicitamente.
        cookies = "; ".join(f"{k}={v}" for k, v in navegador.cookies.items())
        r = navegador.post(
            html.unescape(acao.group(1)),
            data={"username": username, "password": senha_do_usuario(username)},
            headers={"Cookie": cookies},
        )
    destino = r.headers.get("location", "")
    codigo = urllib.parse.parse_qs(urllib.parse.urlparse(destino).query).get("code")
    if r.status_code != 302 or not codigo:
        raise RuntimeError(f"login PKCE de {username} não devolveu o code ({r.status_code})")
    r = httpx.post(
        TOKEN_URL,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": codigo[0],
            "redirect_uri": redirect_uri,
            "code_verifier": verificador,
        },
        **SEM_PROXY,
    )
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def verifica_faturista_web(publico: httpx.Client, hospital: httpx.Client, account_id: str) -> None:
    """S1-BE-02: o faturista usa o portal pelo navegador; as rotas de integração seguem com mTLS."""
    h_faturista = token_pkce("faturista1")
    claims = claims_do_token(h_faturista)
    verifica(
        "Faturista entra pela web (PKCE) com hospital_code no token",
        claims.get("hospital_code") == HOSPITAL_A and claims.get("azp") == "hospaudit-web",
        str({k: claims.get(k) for k in ("azp", "hospital_code")}),
    )
    r = publico.get(f"/api/v1/provider/accounts/{account_id}", headers=h_faturista)
    verifica("Faturista vê a conta do hospital no portal, sem certificado", r.status_code == 200, r.text)
    r = publico.get("/api/v1/provider/accounts", headers=token_de_sistema("hospital-a"))
    verifica("Sistema do hospital no portal sem certificado → 403 na API", r.status_code == 403, r.text)
    for nome, cliente in (("sem", publico), ("com", hospital)):
        r = cliente.post("/api/v1/accounts", json=account_payload("FATURISTA"), headers=h_faturista)
        verifica(f"Faturista não envia conta ({nome} certificado) → 403", r.status_code == 403, r.text)

    verifica_hospital_code_so_admin()


def verifica_hospital_code_so_admin() -> None:
    """O faturista não troca o próprio hospital_code pela API de conta do Keycloak.

    Os usuários do realm não recebem os papéis da conta (``manage-account``). Para provar a segunda
    barreira (user profile: ``hospital_code`` só o admin edita), o teste concede esses papéis ao
    faturista neste ambiente efêmero e tenta a alteração.
    """
    admin_token = httpx.post(
        f"{KEYCLOAK}/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": "admin",
            "password": variavel_do_env("KEYCLOAK_ADMIN_PASSWORD"),
        },
        **SEM_PROXY,
    ).json()["access_token"]
    h_admin = {"Authorization": f"Bearer {admin_token}"}
    admin = f"{KEYCLOAK}/admin/realms/hospaudit"
    params = {"username": "faturista1", "exact": "true"}
    usuario = httpx.get(f"{admin}/users", params=params, headers=h_admin, **SEM_PROXY).json()[0]["id"]
    conta = httpx.get(f"{admin}/clients", params={"clientId": "account"}, headers=h_admin, **SEM_PROXY)
    conta_id = conta.json()[0]["id"]
    papeis = [
        p
        for p in httpx.get(f"{admin}/clients/{conta_id}/roles", headers=h_admin, **SEM_PROXY).json()
        if p["name"] in ("manage-account", "view-profile")
    ]
    httpx.post(
        f"{admin}/users/{usuario}/role-mappings/clients/{conta_id}",
        json=papeis,
        headers=h_admin,
        **SEM_PROXY,
    ).raise_for_status()

    conta_url = f"{KEYCLOAK}/realms/hospaudit/account"
    h_console = {
        **token_pkce("faturista1", "account-console", f"{conta_url}/"),
        "Accept": "application/json",
    }
    perfil = httpx.get(conta_url, headers=h_console, **SEM_PROXY).json()
    perfil["attributes"] = {**perfil.get("attributes", {}), "hospital_code": ["HOSP-B"]}
    r = httpx.post(conta_url, json=perfil, headers=h_console, **SEM_PROXY)
    depois = claims_do_token(token_pkce("faturista1")).get("hospital_code")
    verifica(
        "Faturista não altera o próprio hospital_code no Keycloak",
        r.status_code == 400 and "read-only" in r.text and depois == HOSPITAL_A,
        f"{r.status_code} {r.text[:120]} depois={depois}",
    )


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


def variavel_do_env(nome: str) -> str:
    """Lê um valor do infra/.env gerado por gen-dev-env.sh (senha do Grafana)."""
    for linha in (ROOT / "infra" / ".env").read_text(encoding="utf-8").splitlines():
        chave, _, valor = linha.partition("=")
        if chave.strip() == nome:
            return valor.strip()
    raise KeyError(nome)


def consulta_prometheus(expr: str) -> float:
    r = httpx.get(f"{PROMETHEUS}/api/v1/query", params={"query": expr}, **SEM_PROXY)
    r.raise_for_status()
    resultado = r.json()["data"]["result"]
    return float(resultado[0]["value"][1]) if resultado else 0.0


PRE_AUDITORIAS = 'sum(hospaudit_worker_jobs_total{kind="PRE_AUDIT", outcome="success"})'


def verifica_observabilidade(publico: httpx.Client) -> None:
    """Golden Signals coletados pelo Prometheus e painel provisionado no Grafana."""
    r = publico.get("/metrics")
    verifica("/metrics fora do gateway público → 404", r.status_code == 404, r.text)

    def alvos_no_ar() -> bool:
        r = httpx.get(f"{PROMETHEUS}/api/v1/targets", **SEM_PROXY)
        saude = {t["labels"]["job"]: t["health"] for t in r.json()["data"]["activeTargets"]}
        return saude.get("hospaudit-api") == "up" and saude.get("hospaudit-worker") == "up"

    espera("Prometheus coleta a API e o worker (alvos up)", alvos_no_ar, 120)
    espera(
        "Tráfego e latência do envio de contas registrados no Prometheus",
        lambda: (
            consulta_prometheus(
                'sum(hospaudit_http_request_duration_seconds_count{route="/api/v1/accounts", method="POST"})'
            )
            >= 1
        ),
        60,
    )
    espera(
        "Pré-auditoria registrada nas métricas do worker",
        lambda: consulta_prometheus(PRE_AUDITORIAS) >= 1,
        60,
    )
    espera(
        "Saturação da fila medida (fila em dia)",
        lambda: (
            consulta_prometheus("max(hospaudit_queue_scrape_ok)") == 1
            and consulta_prometheus("max(hospaudit_queue_oldest_ready_seconds)") < 60
        ),
        60,
    )
    credenciais = ("admin", variavel_do_env("GRAFANA_ADMIN_PASSWORD"))
    espera(
        "Grafana no ar com o painel Golden Signals provisionado",
        lambda: (
            httpx.get(
                f"{GRAFANA}/api/dashboards/uid/{DASHBOARD_UID}", auth=credenciais, **SEM_PROXY
            ).status_code
            == 200
        ),
        120,
    )


def resumo_no_github() -> None:
    destino = os.environ.get("GITHUB_STEP_SUMMARY")
    if not destino:
        return
    linhas = ["### Subida da aplicação — teste de ponta a ponta", ""]
    linhas += ["| Verificação | Resultado |", "|---|---|"]
    linhas += [f"| {nome} | {'✅' if ok else '❌'} |" for nome, ok, _ in resultados]
    with open(destino, "a", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")


def verifica_interface_web(publico: httpx.Client) -> None:
    """O gateway serve a interface em "/" com CSP restritiva (com ou sem o build montado)."""
    r = publico.get("/")
    csp = r.headers.get("content-security-policy", "")
    exigidos = ("default-src 'self'", "script-src 'self';", "frame-ancestors 'none'", "object-src 'none'")
    verifica("Interface em / com CSP restritiva no gateway", all(e in csp for e in exigidos), csp)
    if r.status_code == 200:
        scripts = re.findall(r'src="(/assets/[^"]+\.js)"', r.text)
        tipo = publico.get(scripts[0]).headers.get("content-type", "") if scripts else ""
        verifica("Scripts da interface com tipo JavaScript (nosniff)", "javascript" in tipo, tipo)
        rota = publico.get("/auditor/fila")
        verifica(
            "Rota da interface cai no index.html (SPA)",
            rota.status_code == 200 and rota.text == r.text,
            str(rota.status_code),
        )
    else:
        print("      (sem build da interface montado no gateway: só a CSP foi conferida)")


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

    verifica_interface_web(publico)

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

    verifica_faturista_web(publico, hospital, account_id)

    r = publico.get("/api/v1/admin/audit-log/verify", headers=h_gestor)
    integra = r.status_code == 200 and r.json().get("valid") is True
    verifica("Trilha de auditoria íntegra (HMAC)", integra, r.text)

    verifica_observabilidade(publico)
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
