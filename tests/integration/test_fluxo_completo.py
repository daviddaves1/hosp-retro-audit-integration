"""Fluxo de ponta a ponta com a conta de internação do levantamento (dados sintéticos).

recepção → pré-auditoria (fatal + não fatais) → auditor decide → hospital aceita/contesta →
auditor responde → resultado consolidado → conferência do XML → pagamento → indicadores.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from tests.fixtures.contas import GUIDE_A, HOSPITAL_A, HOSPITAL_B, account_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration

PDF = b"%PDF-1.4\n% relatorio cirurgico sintetico\n"


def _findings_by_rule(detail: dict) -> dict[str, dict]:
    return {f["rule_code"]: f for f in detail["findings"]}


def test_fluxo_completo(client, actors, platform):
    # 1. Hospital envia a conta fechada (push) -------------------------------------------------
    r = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a)
    assert r.status_code == 202, r.text
    account_id = r.json()["account_id"]
    assert r.json()["status"] == "RECEIVED"

    # Reenvio idêntico é idempotente
    r2 = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a)
    assert r2.status_code == 200 and r2.json()["duplicate"] is True and r2.json()["account_id"] == account_id

    # Documento de suporte (PDF real pelos bytes mágicos)
    r = client.post(
        f"/api/v1/accounts/{account_id}/documents",
        files={"file": ("relatorio.pdf", PDF, "application/pdf")},
        headers=actors.hospital_a,
    )
    assert r.status_code == 201, r.text
    doc_id = r.json()["id"]

    # 2. Worker executa a pré-auditoria --------------------------------------------------------
    assert run_worker() >= 1
    r = client.get("/api/v1/audit/queue", headers=actors.auditor)
    assert [q["account_id"] for q in r.json()] == [account_id]
    entry = r.json()[0]
    assert entry["status"] == "PENDING_REVIEW" and entry["open_findings"] == 3
    assert entry["payment_deadline"] == "2026-11-22"  # fechamento 23/10 + 30 dias do contrato

    # Detalhe exige atribuição
    assert client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).status_code == 403
    assert (
        client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor).status_code == 200
    )
    assert (
        client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor2).status_code == 409
    )

    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    assert detail["beneficiary_card_last4"] == "0001"
    assert detail["contract_code"] == "PLANO-DEMO-LOCAL" and detail["authorization_linked"] is True
    assert "beneficiary_card_number" not in detail and "patient_ref" not in detail
    findings = _findings_by_rule(detail)
    assert set(findings) == {
        "VALOR_ITEM_DIVERGENTE",
        "ITEM_DUPLICADO",
        "TAXA_SALA_MULTIPLA",
        "ALTO_CUSTO_JUSTIFICATIVA",
    }
    # Regra fatal virou glosa automática
    assert findings["VALOR_ITEM_DIVERGENTE"]["status"] == "AUTO_APPLIED"
    auto = [g for g in detail["glosas"] if g["origin"] == "AUTO_FATAL"]
    assert len(auto) == 1 and Decimal(auto[0]["amount"]) == Decimal("1.00")
    assert findings["TAXA_SALA_MULTIPLA"]["suggested_amount"] == "331.21"

    # Auditor baixa o documento (fica na trilha)
    r = client.get(f"/api/v1/audit/accounts/{account_id}/documents/{doc_id}", headers=actors.auditor)
    assert r.status_code == 200 and r.content == PDF
    # ... mas outro auditor não (a conta não é dele); o gestor vê todas (RNF05)
    url = f"/api/v1/audit/accounts/{account_id}/documents/{doc_id}"
    assert client.get(url, headers=actors.auditor2).status_code == 403
    assert client.get(url, headers=actors.gestor).status_code == 200

    # 3. Decisões do auditor --------------------------------------------------------------------
    early = client.post(f"/api/v1/audit/accounts/{account_id}/complete-review", headers=actors.auditor)
    assert early.status_code == 409  # ainda há ocorrências abertas

    def decide(rule: str, decision: str, **extra):
        return client.post(
            f"/api/v1/audit/findings/{findings[rule]['id']}/decision",
            json={"decision": decision, "note": "Conferido com o relatório cirúrgico anexado.", **extra},
            headers=actors.auditor,
        )

    assert decide("ITEM_DUPLICADO", "CONFIRM").status_code == 200
    assert decide("ALTO_CUSTO_JUSTIFICATIVA", "DISMISS").status_code == 200
    assert decide("TAXA_SALA_MULTIPLA", "CONFIRM").status_code == 200
    assert decide("TAXA_SALA_MULTIPLA", "CONFIRM").status_code == 409  # já decidida
    # Outro auditor não decide conta que não é dele
    other = client.post(
        f"/api/v1/audit/findings/{findings['ITEM_DUPLICADO']['id']}/decision",
        json={"decision": "DISMISS", "note": "tentativa indevida de outro auditor"},
        headers=actors.auditor2,
    )
    assert other.status_code == 403

    r = client.post(f"/api/v1/audit/accounts/{account_id}/complete-review", headers=actors.auditor)
    assert r.status_code == 200 and r.json()["status"] == "AWAITING_PROVIDER"

    # 4. Hospital responde ---------------------------------------------------------------------
    view = client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()
    glosas = {g["rule_code"]: g for g in view["glosas"]}
    assert set(glosas) == {"VALOR_ITEM_DIVERGENTE", "ITEM_DUPLICADO", "TAXA_SALA_MULTIPLA"}
    # S1-BE-03: o portal mostra código e descrição do item glosado (dados que o próprio hospital enviou)
    items = {i["id"]: i for i in detail["items"]}
    for g in view["glosas"]:
        assert g["item_id"] is not None
        assert g["item_code"] == items[g["item_id"]]["code"]
        assert g["item_description"] == items[g["item_id"]]["description"]
    listed = client.get("/api/v1/provider/accounts", headers=actors.hospital_a).json()
    assert [g["item_code"] for g in listed[0]["glosas"]] == [g["item_code"] for g in view["glosas"]]
    notifications = client.get("/api/v1/provider/notifications", headers=actors.hospital_a).json()
    assert any(n["event"] == "GLOSAS_NOTIFIED" for n in notifications)

    # Resultado ainda indisponível
    assert (
        client.get(f"/api/v1/provider/accounts/{account_id}/result", headers=actors.hospital_a).status_code
        == 409
    )

    for rule in ("VALOR_ITEM_DIVERGENTE", "ITEM_DUPLICADO"):
        r = client.post(f"/api/v1/provider/glosas/{glosas[rule]['id']}/accept", headers=actors.hospital_a)
        assert r.status_code == 200 and r.json()["status"] == "ACCEPTED"
    r = client.post(
        f"/api/v1/provider/glosas/{glosas['TAXA_SALA_MULTIPLA']['id']}/contest",
        data={"argument": "Foram dois atos cirúrgicos distintos, com anestesias separadas."},
        files=[("files", ("descricao.pdf", PDF, "application/pdf"))],
        headers=actors.hospital_a,
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "CONTESTED"
    assert client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()[
        "status"
    ] == ("CONTESTED")

    # 5. Auditor mantém a glosa → conta finalizada --------------------------------------------
    r = client.post(
        f"/api/v1/audit/glosas/{glosas['TAXA_SALA_MULTIPLA']['id']}/reply",
        json={
            "decision": "MAINTAIN",
            "reply": "Um único ato anestésico registrado; vale a sala de maior porte.",
        },
        headers=actors.auditor,
    )
    assert r.status_code == 200 and r.json()["status"] == "MAINTAINED"

    result = client.get(f"/api/v1/provider/accounts/{account_id}/result", headers=actors.hospital_a).json()
    assert result["status"] == "FINALIZED"
    total = Decimal(account_payload()["declared_total"])
    assert Decimal(result["total_billed"]) == total
    assert Decimal(result["total_glosa"]) == Decimal("335.69")  # 1,00 + 3,48 + 331,21
    assert Decimal(result["total_approved"]) == total - Decimal("335.69")
    assert Decimal(result["fees_billed"]) == Decimal("1534.08") and Decimal(result["fees_glosa"]) == 0

    # 6. Operadora confere o XML ---------------------------------------------------------------
    def xml_for(lines, total_general, guide=GUIDE_A):
        despesas = "".join(
            f"<ans:despesa><ans:servicosExecutados><ans:codigoProcedimento>{code}</ans:codigoProcedimento>"
            f"<ans:quantidadeExecutada>1</ans:quantidadeExecutada><ans:valorTotal>{value}</ans:valorTotal>"
            f"</ans:servicosExecutados></ans:despesa>"
            for code, value in lines
        )
        return (
            '<ans:mensagemTISS xmlns:ans="http://www.ans.gov.br/padroes/tiss/schemas"><ans:guiaResumoInternacao>'
            f"<ans:numeroGuiaPrestador>{guide}</ans:numeroGuiaPrestador>"
            f"<ans:codigoPrestadorNaOperadora>{HOSPITAL_A}</ans:codigoPrestadorNaOperadora>"
            f"<ans:outrasDespesas>{despesas}</ans:outrasDespesas>"
            f"<ans:valorTotal><ans:valorTotalGeral>{total_general}</ans:valorTotalGeral></ans:valorTotal>"
            "</ans:guiaResumoInternacao></ans:mensagemTISS>"
        ).encode()

    approved = [(line["code"], line["approved"]) for line in result["lines"] if line["counts_in_total"]]
    # Hospital "esqueceu" de tirar a glosa da taxa de sala → divergência
    wrong = [(c, "331.21" if c == "60023120" else v) for c, v in approved]
    r = client.post(
        "/api/v1/operadora/xml-conference",
        content=xml_for(wrong, result["total_approved"]),
        headers={**actors.operadora, "Content-Type": "application/xml"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["result"] == "DIVERGENT"
    assert {d["code"] for d in r.json()["divergences"]} == {"60023120"}
    pay = client.post(
        f"/api/v1/operadora/accounts/{account_id}/payment",
        json={"paid_at": "2026-11-20T10:00:00-03:00"},
        headers=actors.operadora,
    )
    assert pay.status_code == 409  # não paga com XML divergente

    r = client.post(
        "/api/v1/operadora/xml-conference",
        content=xml_for(approved, result["total_approved"]),
        headers={**actors.operadora, "Content-Type": "application/xml"},
    )
    assert r.json()["result"] == "OK" and r.json()["status"] == "XML_CONFERRED"

    pay = client.post(
        f"/api/v1/operadora/accounts/{account_id}/payment",
        json={"paid_at": "2026-11-20T10:00:00-03:00"},
        headers=actors.operadora,
    )
    assert pay.status_code == 200 and pay.json()["status"] == "PAID"

    # 7. Indicadores e linha de base -----------------------------------------------------------
    from datetime import date

    today = date.today().isoformat()
    summary = client.get(
        f"/api/v1/analytics/summary?start=2026-01-01&end={today}", headers=actors.gestor
    ).json()
    assert Decimal(summary["billing"]["total_glosa_effective"]) == Decimal("335.69")
    assert summary["billing"]["by_type"]["ADMINISTRATIVA"]["count"] == 3
    assert summary["times_days"]["closing_to_payment"] == pytest.approx(27.75, abs=0.01)
    assert {"auditor": "auditor1", "decisions": 3} in summary["decisions_per_auditor"]

    r = client.put(
        "/api/v1/analytics/baselines/avg_days_closing_to_payment",
        json={"value": "45", "unit": "dias", "source": "Levantamento manual (exemplo)"},
        headers=actors.gestor,
    )
    assert r.status_code == 200
    comparison = client.get(
        f"/api/v1/analytics/comparison?start=2026-01-01&end={today}", headers=actors.gestor
    ).json()
    days = next(c for c in comparison if c["metric"] == "avg_days_closing_to_payment")
    assert days["baseline"] == 45 and days["delta"] == pytest.approx(-17.25, abs=0.01)

    # 8. Trilha íntegra e completa ---------------------------------------------------------------
    log = client.get(
        f"/api/v1/admin/audit-log?entity_id={account_id}&limit=500", headers=actors.gestor
    ).json()
    actions = {e["action"] for e in log}
    assert {"ACCOUNT_RECEIVED", "PRE_AUDIT_COMPLETED", "ACCOUNT_CLAIMED", "ACCOUNT_VIEWED"} <= actions
    verify = client.get("/api/v1/admin/audit-log/verify", headers=actors.gestor).json()
    assert verify["valid"] is True and verify["entries_checked"] > 10


def test_conta_sem_ocorrencias_finaliza_direto(client, actors, platform):
    items = [
        {
            "seq": 1,
            "category": "OPME",
            "code": "57401",
            "description": "KIT",
            "performed_on": "2026-10-07",
            "quantity": "1",
            "unit_price": "1000.00",
            "total": "1000.00",
        },
        {
            "seq": 2,
            "category": "DIARIA",
            "code": "60000635",
            "description": "Diaria",
            "performed_on": "2026-10-07",
            "quantity": "1",
            "unit_price": "140.52",
            "total": "140.52",
        },
    ]
    r = client.post(
        "/api/v1/accounts", json=account_payload("CONTA-LIMPA", items=items), headers=actors.hospital_a
    )
    account_id = r.json()["account_id"]
    run_worker()
    view = client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_a).json()
    assert view["status"] == "FINALIZED" and view["glosas"] == []
    result = client.get(f"/api/v1/provider/accounts/{account_id}/result", headers=actors.hospital_a).json()
    assert Decimal(result["total_approved"]) == Decimal("1140.52")


def test_guia_de_outro_beneficiario_nao_vincula(client, actors, platform):
    payload = account_payload("CONTA-OUTRA-CARTEIRA", beneficiary_card_number="9000 0000 0000 0999")
    account_id = client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a).json()["account_id"]
    run_worker()
    assert (
        client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor).status_code == 200
    )
    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    assert detail["authorization_linked"] is False
    # Honorários e OPME viram glosa fatal por falta de autorização
    auto = {g["rule_code"] for g in detail["glosas"] if g["origin"] == "AUTO_FATAL"}
    assert "ITEM_NAO_AUTORIZADO" in auto


def test_glosa_manual_e_limite_por_item(client, actors, platform):
    account_id = client.post(
        "/api/v1/accounts", json=account_payload("CONTA-MANUAL"), headers=actors.hospital_a
    ).json()["account_id"]
    run_worker()
    client.post(f"/api/v1/audit/accounts/{account_id}/claim", headers=actors.auditor)
    detail = client.get(f"/api/v1/audit/accounts/{account_id}", headers=actors.auditor).json()
    iopamiron = next(i for i in detail["items"] if i["code"] == "90247655")
    body = {
        "item_id": iopamiron["id"],
        "amount": "50.00",
        "glosa_type": "ASSISTENCIAL",
        "reason": "Contraste acima do volume registrado na descrição cirúrgica.",
    }
    r = client.post(f"/api/v1/audit/accounts/{account_id}/glosas", json=body, headers=actors.auditor)
    assert r.status_code == 201 and r.json()["origin"] == "AUDITOR_MANUAL"
    # Segunda glosa maior que o saldo do item é limitada ao saldo (85,40 - 50,00)
    r = client.post(
        f"/api/v1/audit/accounts/{account_id}/glosas",
        json={**body, "amount": "80.00"},
        headers=actors.auditor,
    )
    assert Decimal(r.json()["amount"]) == Decimal("35.40")
    r = client.post(f"/api/v1/audit/accounts/{account_id}/glosas", json=body, headers=actors.auditor)
    assert r.status_code == 409  # sem saldo


def test_gestor_lista_prestadores_e_contratos(client, actors, platform):
    """S1-BE-03: telas do gestor (prestadores e seletor de regras de escopo CONTRACT)."""
    client.patch(f"/api/v1/admin/hospitals/{HOSPITAL_B}", json={"active": False}, headers=actors.gestor)
    r = client.get("/api/v1/admin/hospitals", headers=actors.gestor)
    assert r.status_code == 200
    hospitals = r.json()
    assert [h["code"] for h in hospitals] == [HOSPITAL_A, HOSPITAL_B]
    assert {h["code"]: h["active"] for h in hospitals} == {HOSPITAL_A: True, HOSPITAL_B: False}
    assert all(h["has_webhook_secret"] is True for h in hospitals)
    # O segredo do webhook só aparece na resposta do cadastro, nunca na listagem
    assert all("webhook_secret" not in h and "webhook_secret_enc" not in h for h in hospitals)
    assert all(secret not in r.text for secret in platform["secrets"].values())
    ativos = client.get("/api/v1/admin/hospitals", params={"active": "true"}, headers=actors.gestor).json()
    assert [h["code"] for h in ativos] == [HOSPITAL_A]

    r = client.get("/api/v1/admin/contracts", headers=actors.gestor)
    assert r.status_code == 200
    contract = next(c for c in r.json() if c["code"] == "PLANO-DEMO-LOCAL")
    assert contract["precedence"] == "OPERATOR_FIRST" and contract["payment_deadline_days"] == 30

    for headers in (actors.auditor, actors.hospital_a, actors.faturista_a):
        assert client.get("/api/v1/admin/hospitals", headers=headers).status_code == 403
        assert client.get("/api/v1/admin/contracts", headers=headers).status_code == 403
