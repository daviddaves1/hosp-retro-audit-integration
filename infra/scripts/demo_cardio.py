"""Roteiro de demonstração (S3-INT-04) com o exemplo cardiovascular da IA da pré-auditoria.

Simula os dois sistemas externos, cada um com o seu certificado de cliente (mTLS) e o seu token:

- o **Tasy** do hospital (HOSP-A), que manda as contas no formato nativo da versão 2021;
- o **SGU** da operadora, que manda carteirinhas e guias autorizadas, confere o XML TISS e
  registra o pagamento.

As pessoas (auditor, faturista e gestor) usam a interface web. Para ensaiar sem ninguém na frente
do computador, o passo ``auditar`` faz pela API o que elas fariam na tela.

Passos (rode na raiz do repositório, com o ambiente no ar):

    bash infra/scripts/demo_cardio.sh preparar   # SGU manda guias; Tasy manda 3 contas; IA analisa
    #   → na web: o auditor confirma as sugestões da IA e conclui; o faturista contesta ou aceita;
    #     o auditor responde à contestação
    bash infra/scripts/demo_cardio.sh auditar    # (ensaio) faz pela API o passo das pessoas
    bash infra/scripts/demo_cardio.sh xml        # SGU manda o XML divergente e depois o corrigido
    bash infra/scripts/demo_cardio.sh pagar      # SGU registra o pagamento
    bash infra/scripts/demo_cardio.sh tudo       # todos os passos em sequência (ensaio completo)

Antes das contas suspeitas, o ``preparar`` manda e finaliza ``HISTORICO`` contas normais de cada
procedimento: os detectores que comparam com o histórico precisam dessa amostra mínima (num banco
novo, como o da produção, ela ainda não existe).

Alvo: por padrão, o ambiente local (credenciais do realm de DESENVOLVIMENTO). Para outro ambiente,
como a produção, use variáveis de ambiente:

    DEMO_HOST=<ip-ou-dns> DEMO_PORT=443 DEMO_CERTS_DIR=/opt/hospaudit/pki \
    DEMO_SECRETS_FILE=/opt/hospaudit/.env.keycloak bash infra/scripts/demo_cardio.sh preparar

- ``DEMO_HOST``/``DEMO_PORT``: o gateway (API e Keycloak na mesma origem); porta padrão 443;
- ``DEMO_CERTS_DIR``: ``ca.crt``, ``hosp-a.crt/.key`` e ``sgu.crt/.key`` (certificados de cliente);
- ``DEMO_SECRETS_FILE``: segredos dos clients e senhas dos usuários (formato do ``.env.keycloak``).

Só dados sintéticos (tests/fixtures/contas_cardio.py). Cada ``preparar`` usa guias novas
(G-DEMO-<rodada>-N e G-HIST-<rodada>-NK), então dá para repetir.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx

_HOST = os.environ.get("DEMO_HOST", "")
_PORT = os.environ.get("DEMO_PORT", "443")
if _HOST:
    _ORIGEM = f"https://{_HOST}" if _PORT == "443" else f"https://{_HOST}:{_PORT}"
    os.environ["E2E_GATEWAY_URL"] = _ORIGEM
    os.environ["E2E_KEYCLOAK_URL"] = _ORIGEM  # o Keycloak é publicado pelo mesmo gateway
if os.environ.get("DEMO_CERTS_DIR"):
    os.environ["E2E_CERTS_DIR"] = os.environ["DEMO_CERTS_DIR"]

sys.path.insert(0, str(Path(__file__).resolve().parent))
import e2e_smoke as e2e  # noqa: E402
from tests.fixtures.contas import CARD_A, HOSPITAL_A, declared_total  # noqa: E402
from tests.fixtures.contas_cardio import CARDIO_CASES, UTI, cardio_authorization, cardio_payload  # noqa: E402

PREFIX = "DEMO-CARDIO"
TASY_VERSION = "2021"
CONTRACT = "PLANO-DEMO-LOCAL"
# Qual conta o faturista contesta no ensaio; as outras ele aceita.
CONTESTED_CASE = "STENT"
NOTE = "Conferido com a prescrição e a descrição cirúrgica (demonstração, dados sintéticos)."
# Contas normais finalizadas por procedimento antes das suspeitas (amostra mínima dos detectores).
HISTORICO = 5

# Login do faturista como no navegador: o redirect tem de ser um dos cadastrados no client web.
REDIRECT_WEB = f"{e2e.GATEWAY}/auth/callback" if _HOST else e2e.WEB_REDIRECT
if _HOST:
    # Fora da máquina local, o Keycloak também responde em HTTPS, com a CA do ambiente.
    e2e.SEM_PROXY["verify"] = e2e.tls()

_SEGREDO_DO_CLIENT = {"hospital-a": "HOSPITAL_A_CLIENT_SECRET", "sgu-integracao": "SGU_CLIENT_SECRET"}
if os.environ.get("DEMO_SECRETS_FILE"):
    _SEGREDOS = dict(
        linha.split("=", 1)
        for linha in Path(os.environ["DEMO_SECRETS_FILE"]).read_text(encoding="utf-8").splitlines()
        if "=" in linha and not linha.lstrip().startswith("#")
    )

    def _segredo(client_id: str) -> str:
        return _SEGREDOS[_SEGREDO_DO_CLIENT[client_id]]

    def _senha(username: str) -> str:
        return _SEGREDOS[f"{username.upper()}_PASSWORD"]

    e2e.segredo_do_cliente = _segredo
    e2e.senha_do_usuario = _senha


# --- clientes ------------------------------------------------------------------------------------


class _RespeitaLimite(httpx.HTTPTransport):
    """O gateway limita a taxa por IP (limit_req) e responde 503 no excesso: espera e tenta de novo."""

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        for tentativa in range(1, 8):
            resposta = super().handle_request(request)
            if resposta.status_code != 503:
                return resposta
            resposta.close()
            time.sleep(0.5 * tentativa)
        return super().handle_request(request)


def _cliente(certificado: str | None = None) -> httpx.Client:
    return httpx.Client(
        base_url=e2e.GATEWAY,
        transport=_RespeitaLimite(verify=e2e.tls(certificado)),
        trust_env=False,
        timeout=30,
    )


class Atores:
    """Clientes HTTP e tokens de cada participante, criados só quando o passo precisa."""

    def __init__(self) -> None:
        self.publico = _cliente()
        self.tasy = _cliente("hosp-a")
        self.sgu = _cliente("sgu")
        self._tokens: dict[str, dict[str, str]] = {}

    def _token(self, nome: str, obter: Any) -> dict[str, str]:
        if nome not in self._tokens:
            self._tokens[nome] = obter()
        return self._tokens[nome]

    @property
    def h_tasy(self) -> dict[str, str]:
        return self._token("tasy", lambda: e2e.token_de_sistema("hospital-a"))

    @property
    def h_sgu(self) -> dict[str, str]:
        return self._token("sgu", lambda: e2e.token_de_sistema("sgu-integracao"))

    @property
    def h_gestor(self) -> dict[str, str]:
        return self._token("gestor", lambda: e2e.token_de_pessoa("gestor1"))

    @property
    def h_auditor(self) -> dict[str, str]:
        return self._token("auditor", lambda: e2e.token_de_pessoa("auditor1"))

    @property
    def h_faturista(self) -> dict[str, str]:
        # O faturista entra como no navegador (PKCE), sem certificado: é pessoa, não sistema.
        return self._token("faturista", lambda: e2e.token_pkce("faturista1", redirect_uri=REDIRECT_WEB))


def titulo(texto: str) -> None:
    print(f"\n== {texto} ==")


def ok(nome: str, resposta: httpx.Response, *esperados: int) -> bool:
    return e2e.verifica(nome, resposta.status_code in esperados, f"{resposta.status_code} {resposta.text}")


# --- Tasy: conta no formato nativo -----------------------------------------------------------------

_SECAO = {
    "HONORARIO": "honorarios",
    "OPME": "opme",
    "TAXA": "taxas",
    "DIARIA": "diarias",
    "MATERIAL": "materiais",
    "MEDICAMENTO": "medicamentos",
}


def _item_tasy(item: dict[str, Any]) -> dict[str, Any]:
    categoria = item["category"]
    base = {"dt": item["performed_on"], "qt": item["quantity"]}
    if categoria == "HONORARIO":
        return {
            **base,
            "cd_procedimento": item["code"],
            "ds_procedimento": item["description"],
            "ds_funcao": item.get("professional_role"),
            "nr_crm": item.get("professional_council_id"),
            "ie_via": item.get("access_route"),
            "vl_medico": item["total"],
        }
    if categoria in ("TAXA", "DIARIA"):
        return {
            **base,
            "cd_item": item["code"],
            "ds_item": item["description"],
            "vl_unitario": item["unit_price"],
            "vl_total": item["total"],
        }
    return {
        **base,
        "cd_material": item["code"],
        "ds_material": item["description"],
        "ds_setor": item.get("sector"),
        "ds_unidade": item.get("unit"),
        "vl_unitario": item["unit_price"],
        "vl_total": item["total"],
    }


def conta_tasy_2021(canonica: dict[str, Any]) -> dict[str, Any]:
    """A conta sintética no formato nativo do Tasy 2021 (adapters/tasy.py)."""
    conta: dict[str, Any] = {
        "nr_conta": canonica["external_id"],
        "nr_guia": canonica["guide_number"],
        "cd_carteirinha": canonica["beneficiary_card_number"],
        "nr_prontuario": canonica["patient_ref"],
        "dt_entrada": canonica["admission_at"],
        "dt_saida": canonica["discharge_at"],
        "dt_fechamento": canonica["closed_at"],
        "ie_tipo_atendimento": "1",
        "ds_acomodacao": canonica["accommodation"],
        "cd_procedimento_principal": canonica["main_procedure_code"],
        "cd_cid_principal": canonica["cid_code"],
        "vl_total_geral": canonica["declared_total"],
    }
    for item in canonica["items"]:
        conta.setdefault(_SECAO[item["category"]], []).append(_item_tasy(item))
    return conta


# --- SGU: XML TISS -----------------------------------------------------------------------------------


def xml_tiss(guia: str, linhas: list[tuple[str, str]], total_geral: str) -> bytes:
    """Guia de resumo de internação mínima, com o que a conferência lê (operadora/xml_tiss.py)."""
    despesas = "".join(
        "<ans:despesa><ans:servicosExecutados>"
        f"<ans:codigoProcedimento>{codigo}</ans:codigoProcedimento>"
        "<ans:quantidadeExecutada>1</ans:quantidadeExecutada>"
        f"<ans:valorTotal>{valor}</ans:valorTotal>"
        "</ans:servicosExecutados></ans:despesa>"
        for codigo, valor in linhas
    )
    return (
        '<ans:mensagemTISS xmlns:ans="http://www.ans.gov.br/padroes/tiss/schemas">'
        "<ans:guiaResumoInternacao>"
        f"<ans:numeroGuiaPrestador>{guia}</ans:numeroGuiaPrestador>"
        f"<ans:codigoPrestadorNaOperadora>{HOSPITAL_A}</ans:codigoPrestadorNaOperadora>"
        f"<ans:outrasDespesas>{despesas}</ans:outrasDespesas>"
        f"<ans:valorTotal><ans:valorTotalGeral>{total_geral}</ans:valorTotalGeral></ans:valorTotal>"
        "</ans:guiaResumoInternacao></ans:mensagemTISS>"
    ).encode()


# --- contas da rodada ----------------------------------------------------------------------------


def contas_da_rodada(a: Atores) -> list[dict[str, Any]]:
    """Contas da última rodada do ``preparar`` (a API lista da mais recente para a mais antiga)."""
    r = a.tasy.get("/api/v1/provider/accounts", params={"limit": 200}, headers=a.h_tasy)
    r.raise_for_status()
    demo = [c for c in r.json() if c["external_id"].startswith(f"{PREFIX}-")]
    if not demo:
        raise SystemExit("Nenhuma conta da demonstração: rode antes o passo 'preparar'.")
    rodada = demo[0]["external_id"].split("-")[2]
    return [c for c in demo if c["external_id"].split("-")[2] == rodada]


def caso(conta: dict[str, Any]) -> str:
    return str(conta["external_id"]).rsplit("-", 1)[1]


# --- passos --------------------------------------------------------------------------------------


def preparar(a: Atores) -> None:
    rodada = uuid.uuid4().hex[:6].upper()
    titulo(f"Preparação (rodada {rodada})")
    e2e.espera("Gateway e API no ar", lambda: a.publico.get("/health/ready").status_code == 200, 120)

    r = a.publico.post(
        "/api/v1/admin/hospitals", json={"code": HOSPITAL_A, "name": "Hospital A"}, headers=a.h_gestor
    )
    ok("Prestador HOSP-A cadastrado", r, 201, 409)

    titulo("SGU da operadora (mTLS)")
    cartoes = {"cards": [{"card_number": CARD_A, "contract_code": CONTRACT}]}
    ok(
        "Carteirinha vinculada ao contrato",
        a.sgu.put("/api/v1/operadora/cards", json=cartoes, headers=a.h_sgu),
        200,
    )
    guias: dict[str, str] = {}
    for n, nome in enumerate(CARDIO_CASES, 1):
        guias[nome] = f"G-DEMO-{rodada}-{n}"
        autorizacao = {**cardio_authorization(nome), "guide_number": guias[nome]}
        r = a.sgu.put("/api/v1/operadora/authorizations", json=autorizacao, headers=a.h_sgu)
        ok(f"Guia {guias[nome]} autorizada ({nome.lower()})", r, 200)

    historico(a, rodada)

    titulo(f"Tasy do hospital, formato nativo {TASY_VERSION} (mTLS)")
    ids: dict[str, str] = {}
    for nome in CARDIO_CASES:
        canonica = {**cardio_payload(nome, f"{PREFIX}-{rodada}-{nome}"), "guide_number": guias[nome]}
        r = a.tasy.post(
            f"/api/v1/adapters/tasy/{TASY_VERSION}/accounts", json=conta_tasy_2021(canonica), headers=a.h_tasy
        )
        if ok(f"Conta {canonica['external_id']} recebida", r, 202):
            ids[nome] = r.json()["account_id"]

    def pre_auditadas() -> bool:
        estados = [
            a.tasy.get(f"/api/v1/provider/accounts/{i}", headers=a.h_tasy).json()["status"]
            for i in ids.values()
        ]
        return all(s != "RECEIVED" for s in estados)

    e2e.espera("Pré-auditoria (regras + IA local) concluída", pre_auditadas, 120, 1.0)

    titulo("Fila do auditor")
    fila = a.publico.get("/api/v1/audit/queue", headers=a.h_auditor).json()
    for entrada in fila:
        if entrada["account_id"] in ids.values():
            print(
                f"  {entrada['external_id']}: {entrada['open_findings']} ocorrência(s) aberta(s), "
                f"status {entrada['status']}"
            )
    print(
        "\nAgora, na web (" + web_url(a) + "):\n"
        "  1. auditor1: assuma cada conta, confira as sugestões da IA (com a evidência) e conclua;\n"
        "  2. faturista1: aceite ou conteste as glosas (com anexo);\n"
        "  3. auditor1: responda à contestação.\n"
        "Depois: bash infra/scripts/demo_cardio.sh xml   (ou 'auditar' para o ensaio sem pessoas)"
    )


def _normal(nome: str, item: dict[str, Any]) -> bool:
    """Fora o item injetado de cada caso: é a conta como as outras do mesmo procedimento."""
    return not (
        (nome == "STENT" and item["code"] == "98000901")  # abciximabe (custo)
        or (nome == "VALVULA" and item["code"] == "98000102")  # pantoprazol (redundância)
        or (nome == "REVASCULARIZACAO" and item["code"] == "98000301" and item.get("sector") == UTI)
    )


def historico(a: Atores, rodada: str) -> None:
    """Contas normais de cada procedimento, finalizadas, para os detectores terem com que comparar."""
    titulo(f"Histórico: {HISTORICO} contas finalizadas por procedimento (Tasy e auditor)")
    ids: dict[str, str] = {}
    for n, nome in enumerate(CARDIO_CASES, 1):
        for k in range(1, HISTORICO + 1):
            guia = f"G-HIST-{rodada}-{n}{k}"
            autorizacao = {**cardio_authorization(nome), "guide_number": guia}
            r = a.sgu.put("/api/v1/operadora/authorizations", json=autorizacao, headers=a.h_sgu)
            r.raise_for_status()
            canonica = cardio_payload(nome, f"DEMO-HIST-{rodada}-{nome}-{k}")
            itens = [i for i in canonica["items"] if _normal(nome, i)]
            canonica.update(
                guide_number=guia,
                patient_ref=f"PRONT-HIST-{rodada}-{n}{k}",
                items=itens,
                declared_total=declared_total(itens),
            )
            r = a.tasy.post(
                f"/api/v1/adapters/tasy/{TASY_VERSION}/accounts",
                json=conta_tasy_2021(canonica),
                headers=a.h_tasy,
            )
            r.raise_for_status()
            ids[canonica["external_id"]] = r.json()["account_id"]

    def estado(cid: str) -> str:
        return str(a.tasy.get(f"/api/v1/provider/accounts/{cid}", headers=a.h_tasy).json()["status"])

    e2e.espera(
        f"{len(ids)} contas de histórico pré-auditadas",
        lambda: all(estado(c) != "RECEIVED" for c in ids.values()),
        180,
        1.0,
    )
    # O auditor revisa e conclui (sem glosa): a conta fica FINALIZED e entra no histórico.
    for cid in ids.values():
        if estado(cid) != "PENDING_REVIEW":
            continue
        a.publico.post(f"/api/v1/audit/accounts/{cid}/claim", headers=a.h_auditor).raise_for_status()
        detalhe = a.publico.get(f"/api/v1/audit/accounts/{cid}", headers=a.h_auditor).json()
        for f in detalhe["findings"]:
            if f["status"] == "OPEN":
                a.publico.post(
                    f"/api/v1/audit/findings/{f['id']}/decision",
                    json={"decision": "DISMISS", "note": NOTE},
                    headers=a.h_auditor,
                ).raise_for_status()
        a.publico.post(f"/api/v1/audit/accounts/{cid}/complete-review", headers=a.h_auditor)
    for nome in CARDIO_CASES:
        finais = [estado(c) for e, c in ids.items() if e.split("-")[3] == nome]
        e2e.verifica(
            f"{nome}: {finais.count('FINALIZED')}/{HISTORICO} contas de histórico finalizadas",
            finais.count("FINALIZED") == HISTORICO,
            str(finais),
        )


def web_url(a: Atores) -> str:
    """O frontend pelo gateway, se já estiver servido lá; senão o servidor do Vite."""
    if _HOST:
        return e2e.GATEWAY
    try:
        r = a.publico.get("/")
        if r.status_code == 200 and "text/html" in r.headers.get("content-type", ""):
            return e2e.GATEWAY
    except httpx.HTTPError:
        pass
    return "http://localhost:5173"


def auditar(a: Atores) -> None:
    """Ensaio: o que auditor e faturista fariam na tela, feito pela API."""
    contas = contas_da_rodada(a)
    titulo("Auditor (ensaio pela API)")
    for conta in contas:
        if conta["status"] != "PENDING_REVIEW":
            continue
        cid = conta["id"]
        ok(
            f"{conta['external_id']}: assumida",
            a.publico.post(f"/api/v1/audit/accounts/{cid}/claim", headers=a.h_auditor),
            200,
        )
        detalhe = a.publico.get(f"/api/v1/audit/accounts/{cid}", headers=a.h_auditor).json()
        for f in detalhe["findings"]:
            if f["status"] != "OPEN":
                continue
            decisao = "CONFIRM" if f["source"] == "AI" else "DISMISS"
            r = a.publico.post(
                f"/api/v1/audit/findings/{f['id']}/decision",
                json={"decision": decisao, "note": NOTE},
                headers=a.h_auditor,
            )
            ok(f"  {f['rule_code']}: {'confirmada' if decisao == 'CONFIRM' else 'descartada'}", r, 200)
        r = a.publico.post(f"/api/v1/audit/accounts/{cid}/complete-review", headers=a.h_auditor)
        ok(f"  revisão concluída → {r.json().get('status') if r.is_success else r.status_code}", r, 200)

    titulo("Faturista no portal (ensaio pela API, login PKCE)")
    for conta in contas_da_rodada(a):
        for g in conta["glosas"]:
            if g["status"] != "NOTIFIED":
                continue
            if caso(conta) == CONTESTED_CASE:
                r = a.publico.post(
                    f"/api/v1/provider/glosas/{g['id']}/contest",
                    data={
                        "argument": "Paciente com indicação do medicamento conforme laudo anexo (sintético)."
                    },
                    files=[
                        (
                            "files",
                            ("laudo-sintetico.pdf", b"%PDF-1.4\n% documento sintetico\n", "application/pdf"),
                        )
                    ],
                    headers=a.h_faturista,
                )
                ok(f"{conta['external_id']}: glosa de R$ {g['amount']} contestada com anexo", r, 200)
            else:
                r = a.publico.post(f"/api/v1/provider/glosas/{g['id']}/accept", headers=a.h_faturista)
                ok(f"{conta['external_id']}: glosa de R$ {g['amount']} aceita", r, 200)

    titulo("Auditor responde à contestação")
    for conta in contas_da_rodada(a):
        for g in conta["glosas"]:
            if g["status"] == "CONTESTED":
                r = a.publico.post(
                    f"/api/v1/audit/glosas/{g['id']}/reply",
                    json={
                        "decision": "MAINTAIN",
                        "reply": "O equivalente do catálogo atende à indicação (sintético).",
                    },
                    headers=a.h_auditor,
                )
                ok(f"{conta['external_id']}: glosa mantida", r, 200)
    for conta in contas_da_rodada(a):
        print(f"  {conta['external_id']}: {conta['status']}")


def xml(a: Atores) -> None:
    titulo("SGU confere o XML TISS (mTLS)")
    finalizadas = [c for c in contas_da_rodada(a) if c["status"] in ("FINALIZED", "XML_DIVERGENT")]
    if not finalizadas:
        e2e.verifica("Há conta finalizada para conferir o XML", False, "conclua a auditoria antes")
        return
    for conta in finalizadas:
        resultado = a.tasy.get(f"/api/v1/provider/accounts/{conta['id']}/result", headers=a.h_tasy).json()
        linhas = [(li["code"], li["approved"]) for li in resultado["lines"] if li["counts_in_total"]]
        glosadas = {
            li["code"]: li["billed"]
            for li in resultado["lines"]
            if li["counts_in_total"] and Decimal(li["glosa"]) > 0
        }
        envia = lambda corpo: a.sgu.post(  # noqa: E731
            "/api/v1/operadora/xml-conference",
            content=corpo,
            headers={**a.h_sgu, "Content-Type": "application/xml"},
        )
        if glosadas:
            # O hospital gerou o XML sem tirar a glosa de um item: a conferência aponta a diferença.
            codigo, cobrado = next(iter(glosadas.items()))
            errado = [(c, cobrado if c == codigo else v) for c, v in linhas]
            # O total também sai sem a glosa: com glosa da conta inteira (ex.: custo atípico da fase),
            # a conferência compara só o total geral.
            a_mais = sum(Decimal(v) for _, v in errado) - sum(Decimal(v) for _, v in linhas)
            total_errado = str(Decimal(resultado["total_approved"]) + a_mais)
            r = envia(xml_tiss(conta["guide_number"], errado, total_errado))
            divergente = r.is_success and r.json()["result"] == "DIVERGENT"
            e2e.verifica(
                f"{conta['external_id']}: XML com a glosa esquecida → divergente", divergente, r.text
            )
            for d in r.json().get("divergences", []) if r.is_success else []:
                print(f"    {d['code']}: esperado {d['expected']}, recebido {d['received']}")
        r = envia(xml_tiss(conta["guide_number"], linhas, resultado["total_approved"]))
        conferido = r.is_success and r.json()["status"] == "XML_CONFERRED"
        e2e.verifica(f"{conta['external_id']}: XML corrigido → conferido", conferido, r.text)


def pagar(a: Atores) -> None:
    titulo("SGU registra o pagamento (mTLS)")
    conferidas = [c for c in contas_da_rodada(a) if c["status"] == "XML_CONFERRED"]
    if not conferidas:
        e2e.verifica("Há conta com XML conferido para pagar", False, "rode o passo 'xml' antes")
        return
    for conta in conferidas:
        r = a.sgu.post(
            f"/api/v1/operadora/accounts/{conta['id']}/payment",
            json={"paid_at": datetime.now(UTC).isoformat()},
            headers=a.h_sgu,
        )
        e2e.verifica(f"{conta['external_id']}: paga", r.is_success and r.json()["status"] == "PAID", r.text)


PASSOS = {"preparar": [preparar], "auditar": [auditar], "xml": [xml], "pagar": [pagar]}
PASSOS["tudo"] = [preparar, auditar, xml, pagar]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("passo", choices=list(PASSOS))
    args = parser.parse_args(argv)
    atores = Atores()
    inicio = time.monotonic()
    for passo in PASSOS[args.passo]:
        passo(atores)
    falhas = [nome for nome, sucesso, _ in e2e.resultados if not sucesso]
    total, segundos = len(e2e.resultados), time.monotonic() - inicio
    print(f"\n{total - len(falhas)}/{total} etapas OK em {segundos:.0f}s")
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
