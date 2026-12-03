"""Autenticação, autorização, isolamento entre prestadores, minimização de dados e trilha imutável."""

from __future__ import annotations

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import text

from hospaudit.config import Settings, get_settings
from tests.fixtures.contas import HOSPITAL_A, account_payload
from tests.integration.conftest import run_worker

pytestmark = pytest.mark.integration


def test_sem_token_ou_token_invalido(client, make_token, platform):
    assert client.get("/api/v1/audit/queue").status_code == 401
    bad = {
        "expirado": make_token("AUDITOR", exp_in=-120),
        "emissor": make_token("AUDITOR", issuer="https://evil.test/realms/x"),
        "audiencia": make_token("AUDITOR", audience="outra-api"),
        "chave": make_token("AUDITOR", key=rsa.generate_private_key(public_exponent=65537, key_size=2048)),
        "hs256": make_token("AUDITOR", key="segredo-compartilhado-com-32-bytes!!", algorithm="HS256"),
    }
    for name, token in bad.items():
        r = client.get("/api/v1/audit/queue", headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 401, name
        assert r.headers["WWW-Authenticate"] == "Bearer"
    unsigned = "eyJhbGciOiJub25lIn0.eyJzdWIiOiJ4In0."
    assert (
        client.get("/api/v1/audit/queue", headers={"Authorization": f"Bearer {unsigned}"}).status_code == 401
    )


def test_perfis(client, actors, make_token, platform):
    assert client.get("/api/v1/audit/queue", headers=actors.hospital_a).status_code == 403
    assert client.post("/api/v1/accounts", json=account_payload(), headers=actors.auditor).status_code == 403
    assert client.get("/api/v1/rules", headers=actors.hospital_a).status_code == 403
    assert client.post("/api/v1/rules", json={}, headers=actors.auditor).status_code == 403
    assert client.get("/api/v1/admin/audit-log", headers=actors.auditor).status_code == 403
    assert client.put("/api/v1/operadora/cards", json={"cards": []}, headers=actors.gestor).status_code == 403
    no_roles = {"Authorization": f"Bearer {make_token(username='ninguem')}"}
    assert client.get("/api/v1/audit/queue", headers=no_roles).status_code == 403
    hospital_sem_codigo = {"Authorization": f"Bearer {make_token('HOSPITAL')}"}
    assert client.get("/api/v1/provider/accounts", headers=hospital_sem_codigo).status_code == 403


def test_prestador_inativo_ou_desconhecido(client, actors, make_token, platform):
    unknown = {"Authorization": f"Bearer {make_token('HOSPITAL', hospital_code='HOSP-X')}"}
    assert client.post("/api/v1/accounts", json=account_payload(), headers=unknown).status_code == 403
    client.patch(f"/api/v1/admin/hospitals/{HOSPITAL_A}", json={"active": False}, headers=actors.gestor)
    assert (
        client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).status_code == 403
    )


def test_isolamento_entre_hospitais(client, actors, platform):
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    assert client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.hospital_b).status_code == 404
    assert client.get("/api/v1/provider/accounts", headers=actors.hospital_b).json() == []
    pdf = {"file": ("x.pdf", b"%PDF-1.4 x", "application/pdf")}
    assert (
        client.post(
            f"/api/v1/accounts/{account_id}/documents", files=pdf, headers=actors.hospital_b
        ).status_code
        == 404
    )


def test_minimizacao_rejeita_dados_pessoais(client, actors, platform):
    payload = account_payload()
    payload["patient_name"] = "Fulano"
    r = client.post("/api/v1/accounts", json=payload, headers=actors.hospital_a)
    assert r.status_code == 422
    assert "Fulano" not in r.text  # o valor nunca é ecoado no erro
    # Nada sensível persistido: só pseudônimo e últimos dígitos
    ok = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a)
    from hospaudit.db import get_engine

    with get_engine().connect() as conn:
        row = conn.execute(text("SELECT card_last4, card_hash, patient_ref_hash FROM accounts")).one()
        dump = conn.execute(text("SELECT row_to_json(a)::text FROM accounts a")).scalar_one()
    assert ok.status_code == 202
    assert row.card_last4 == "0001" and len(row.card_hash) == 32
    assert "9000 0000 0000 0001" not in dump and "PRONT-000001" not in dump


def test_rejeicao_por_total_e_reenvio_corrigido(client, actors, platform):
    wrong = account_payload("CONTA-REJ", declared_total="999.99")
    r = client.post("/api/v1/accounts", json=wrong, headers=actors.hospital_a)
    assert r.status_code == 422
    body = r.json()
    assert body["status"] == "REJECTED" and "total declarado" in body["reasons"][0]
    # Mesmo external_id com conteúdo diferente não-rejeitado → conflito; rejeitado → aceita correção
    fixed = client.post("/api/v1/accounts", json=account_payload("CONTA-REJ"), headers=actors.hospital_a)
    assert fixed.status_code == 202
    changed = account_payload("CONTA-REJ", accommodation="Apartamento")
    assert client.post("/api/v1/accounts", json=changed, headers=actors.hospital_a).status_code == 409


def test_upload_valida_tipo_real(client, actors, platform):
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    exe = {"file": ("laudo.pdf", b"MZ\x90\x00 executavel", "application/pdf")}
    r = client.post(f"/api/v1/accounts/{account_id}/documents", files=exe, headers=actors.hospital_a)
    assert r.status_code == 422 and "não permitido" in r.json()["detail"]
    png = {"file": ("../../etc/img.png", b"\x89PNG\r\n\x1a\n....", "image/png")}
    r = client.post(f"/api/v1/accounts/{account_id}/documents", files=png, headers=actors.hospital_a)
    assert r.status_code == 201 and r.json()["filename"] == "img.png"
    # Em repouso o arquivo está cifrado
    from hospaudit.db import get_engine

    with get_engine().connect() as conn:
        blob = conn.execute(text("SELECT data_enc FROM attachments")).scalar_one()
    assert b"PNG" not in bytes(blob)


def test_cabecalhos_de_seguranca_e_limite_de_corpo(client, actors, platform):
    r = client.get("/health/live", headers={"X-Request-ID": "abcdef12-req"})
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "default-src 'none'" in r.headers["Content-Security-Policy"]
    assert r.headers["X-Request-ID"] == "abcdef12-req"
    r = client.get("/health/live", headers={"X-Request-ID": "<script>"})
    assert r.headers["X-Request-ID"] != "<script>"
    big = client.post(
        "/api/v1/accounts",
        content=b"x",
        headers={**actors.hospital_a, "Content-Length": str(40 * 1024 * 1024)},
    )
    assert big.status_code == 413
    assert client.get("/health/ready").json()["status"] == "ok"


def test_vinculo_com_certificado_mtls(app, client, actors, platform):
    strict = Settings(require_client_cert_binding=True)
    app.dependency_overrides[get_settings] = lambda: strict
    try:
        assert client.get("/api/v1/provider/accounts", headers=actors.hospital_a).status_code == 403
        wrong_cn = {"X-SSL-Client-Verify": "SUCCESS", "X-SSL-Client-CN": "HOSP-B"}
        assert (
            client.get("/api/v1/provider/accounts", headers={**actors.hospital_a, **wrong_cn}).status_code
            == 403
        )
        right = {"X-SSL-Client-Verify": "SUCCESS", "X-SSL-Client-CN": HOSPITAL_A}
        assert (
            client.get("/api/v1/provider/accounts", headers={**actors.hospital_a, **right}).status_code == 200
        )
        operadora_cn = {"X-SSL-Client-Verify": "SUCCESS", "X-SSL-Client-CN": "sgu-integracao"}
        r = client.put(
            "/api/v1/operadora/cards",
            json={"cards": [{"card_number": "9000 0000 0000 0002", "contract_code": "PLANO-DEMO-LOCAL"}]},
            headers={**actors.operadora, **operadora_cn},
        )
        assert r.status_code == 200
        # Usuário humano (auditor) não precisa de certificado de cliente
        assert client.get("/api/v1/audit/queue", headers=actors.auditor).status_code == 200
    finally:
        app.dependency_overrides.pop(get_settings)


def test_faturista_web_usa_o_portal_sem_certificado(app, client, actors, platform):
    """S1-BE-02 (ADR-003): a pessoa do hospital entra pela web; o sistema continua com mTLS."""
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    run_worker()
    strict = Settings(require_client_cert_binding=True)
    app.dependency_overrides[get_settings] = lambda: strict
    try:
        # Faturista: portal liberado sem certificado, só com as contas do próprio hospital
        r = client.get("/api/v1/provider/accounts", headers=actors.faturista_a)
        assert r.status_code == 200
        assert [a["id"] for a in r.json()] == [account_id]
        assert (
            client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.faturista_a).status_code
            == 200
        )
        assert client.get("/api/v1/provider/notifications", headers=actors.faturista_a).status_code == 200
        # Isolamento por hospital_code vale igual para a pessoa
        assert client.get("/api/v1/provider/accounts", headers=actors.faturista_b).json() == []
        assert (
            client.get(f"/api/v1/provider/accounts/{account_id}", headers=actors.faturista_b).status_code
            == 404
        )
        # O sistema do hospital continua obrigado a usar mTLS no portal
        assert client.get("/api/v1/provider/accounts", headers=actors.hospital_a).status_code == 403
    finally:
        app.dependency_overrides.pop(get_settings)


@pytest.mark.parametrize("strict", [False, True], ids=["sem-vinculo-mtls", "com-vinculo-mtls"])
def test_faturista_web_nunca_usa_as_rotas_de_integracao(app, client, actors, make_token, platform, strict):
    """Token da interface web não envia conta nem documento, nem com certificado válido."""
    account_id = client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a).json()[
        "account_id"
    ]
    app.dependency_overrides[get_settings] = lambda: Settings(require_client_cert_binding=strict)
    cert_a = {"X-SSL-Client-Verify": "SUCCESS", "X-SSL-Client-CN": HOSPITAL_A}
    try:
        for extra in ({}, cert_a):
            web = {**actors.faturista_a, **extra}
            assert client.post("/api/v1/accounts", json=account_payload(), headers=web).status_code == 403
            assert client.get("/api/v1/adapters", headers=web).status_code == 403
            assert client.post("/api/v1/adapters/tasy/1/accounts", json={}, headers=web).status_code == 403
            pdf = {"file": ("x.pdf", b"%PDF-1.4 x", "application/pdf")}
            r = client.post(f"/api/v1/accounts/{account_id}/documents", files=pdf, headers=web)
            assert r.status_code == 403
        # Nem a operadora: mesmo que um token web trouxesse o papel, a integração do SGU é só de sistema
        web_operadora = {"Authorization": f"Bearer {make_token('OPERADORA', azp='hospaudit-web')}"}
        assert (
            client.put("/api/v1/operadora/cards", json={"cards": []}, headers=web_operadora).status_code
            == 403
        )
        # Pessoa com papel HOSPITAL e sem hospital_code continua barrada
        sem_codigo = {"Authorization": f"Bearer {make_token('HOSPITAL', azp='hospaudit-web')}"}
        assert client.get("/api/v1/provider/accounts", headers=sem_codigo).status_code == 403
    finally:
        app.dependency_overrides.pop(get_settings)


def test_trilha_e_imutavel_no_banco(client, actors, platform):
    from sqlalchemy.exc import DBAPIError

    from hospaudit.db import get_engine

    client.post("/api/v1/accounts", json=account_payload(), headers=actors.hospital_a)
    for sql in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(DBAPIError, match="somente inserção"), get_engine().begin() as conn:
            conn.execute(text(sql))
    assert client.get("/api/v1/admin/audit-log/verify", headers=actors.gestor).json()["valid"] is True


def test_trilha_detecta_adulteracao(session):
    """Mesmo com o trigger desligado por um superusuário, a cadeia de hashes denuncia a alteração."""
    from hospaudit.security import audit_trail

    first = audit_trail.record(session, action="A", entity_type="t", entity_id="1", details={"v": 1})
    audit_trail.record(session, action="B", entity_type="t", entity_id="2", details={"v": 2})
    session.commit()
    session.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete"))
    session.execute(text("UPDATE audit_log SET details = '{\"v\": 99}' WHERE id = :id"), {"id": first.id})
    session.execute(text("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_update_delete"))
    session.commit()
    result = audit_trail.verify_chain(session)
    assert result.valid is False and result.first_invalid_id == first.id
    # restaura para não contaminar outros testes
    session.execute(text("ALTER TABLE audit_log DISABLE TRIGGER audit_log_no_update_delete"))
    session.execute(text("DELETE FROM audit_log WHERE id >= :id"), {"id": first.id})
    session.execute(text("ALTER TABLE audit_log ENABLE TRIGGER audit_log_no_update_delete"))
    session.commit()
