"""Testes unitários das peças de segurança."""

from __future__ import annotations

import base64
import socket
from datetime import UTC, datetime

import pytest

from hospaudit.config import Settings
from hospaudit.security import crypto, pseudonym
from hospaudit.security.audit_trail import GENESIS, compute_hash
from hospaudit.security.outbound import UnsafeWebhookTarget, sign, validate_webhook_url, verify_signature

KEY = base64.b64encode(b"k" * 32).decode()


def test_pseudonimo_estavel_e_separado_por_finalidade():
    a = pseudonym.card_hash("9000 0000 0000 0001")
    assert a == pseudonym.card_hash("9000.0000.0000.0001")  # normalização
    assert a != pseudonym.patient_ref_hash("9000 0000 0000 0001")  # domínios separados
    assert len(a) == 32
    assert pseudonym.last4("9000 0000 0000 0001") == "0001"


def test_pseudonimo_rejeita_vazio():
    with pytest.raises(ValueError, match="vazio"):
        pseudonym.card_hash(" -- ")


def test_criptografia_roundtrip_e_contexto():
    blob = crypto.encrypt(b"laudo", context="attachment:1")
    assert b"laudo" not in blob
    assert crypto.decrypt(blob, context="attachment:1") == b"laudo"
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(blob, context="attachment:2")  # copiado para outra conta não decifra
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(crypto.DecryptionError):
        crypto.decrypt(tampered, context="attachment:1")


def test_assinatura_webhook():
    sig = sign("segredo", 1700000000, b'{"a":1}')
    assert sig.startswith("sha256=")
    assert verify_signature("segredo", 1700000000, b'{"a":1}', sig)
    assert not verify_signature("segredo", 1700000001, b'{"a":1}', sig)
    assert not verify_signature("outro", 1700000000, b'{"a":1}', sig)


@pytest.mark.parametrize(
    ("url", "ip"),
    [
        ("https://h.test/hook", "10.0.0.5"),
        ("https://h.test/hook", "127.0.0.1"),
        ("https://h.test/hook", "169.254.169.254"),  # metadados de nuvem
        ("https://h.test/hook", "::1"),
        ("https://h.test/hook", "100.64.0.10"),  # CGNAT: não é privado, mas também não é público
    ],
)
def test_ssrf_bloqueia_destinos_internos(monkeypatch, url, ip):
    family = socket.AF_INET6 if ":" in ip else socket.AF_INET
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(family, 1, 6, "", (ip, 443))])
    with pytest.raises(UnsafeWebhookTarget):
        validate_webhook_url(url, Settings(environment="test", allow_private_webhook_targets=False))


def test_ssrf_permite_destino_publico_https(monkeypatch):
    monkeypatch.setattr(
        socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, 1, 6, "", ("200.160.2.3", 443))]
    )
    validate_webhook_url(
        "https://hospital.example/hook", Settings(environment="test", allow_private_webhook_targets=False)
    )


@pytest.mark.parametrize(
    "url", ["http://h.test/x", "ftp://h.test/x", "https://user:pw@h.test/x", "https:///x"]
)
def test_webhook_exige_https_sem_credenciais(url):
    with pytest.raises(UnsafeWebhookTarget):
        validate_webhook_url(url, Settings(environment="test"), resolve=False)


def test_producao_exige_chaves_fortes_e_https():
    base = {
        "environment": "production",
        "oidc_issuer": "https://idp/realms/x",
        "allow_private_webhook_targets": False,
    }
    with pytest.raises(ValueError, match="obrigatória"):
        Settings(**base)
    with pytest.raises(ValueError, match="32 bytes") as exc_info:
        Settings(
            **base,
            pseudonymization_key=base64.b64encode(b"curta").decode(),
            encryption_key=KEY,
            audit_chain_key=KEY,
        )
    assert KEY not in str(exc_info.value)  # segredo nunca aparece na mensagem de erro
    with pytest.raises(ValueError, match="HTTPS"):
        Settings(
            **{**base, "oidc_issuer": "http://idp"},
            pseudonymization_key=KEY,
            encryption_key=KEY,
            audit_chain_key=KEY,
        )
    with pytest.raises(ValueError, match="webhooks"):
        Settings(
            **{**base, "allow_private_webhook_targets": True},
            pseudonymization_key=KEY,
            encryption_key=KEY,
            audit_chain_key=KEY,
        )
    ok = Settings(**base, pseudonymization_key=KEY, encryption_key=KEY, audit_chain_key=KEY)
    assert ok.key_bytes("encryption_key") == b"k" * 32
    assert KEY not in repr(ok)


def test_producao_exige_url_do_banco(monkeypatch):
    monkeypatch.delenv("HOSPAUDIT_DATABASE_URL", raising=False)
    with pytest.raises(ValueError, match="HOSPAUDIT_DATABASE_URL"):
        Settings(
            environment="production",
            oidc_issuer="https://idp/realms/x",
            pseudonymization_key=KEY,
            encryption_key=KEY,
            audit_chain_key=KEY,
        )
    dev = Settings(environment="development")
    assert dev.database_url is None  # sem padrão embutido no código


def test_hash_da_trilha_muda_com_qualquer_campo():
    args = {
        "prev_hash": GENESIS,
        "at": datetime(2026, 1, 1, tzinfo=UTC),
        "actor": "auditor1",
        "actor_roles": ["AUDITOR"],
        "action": "FINDING_DECIDED",
        "entity_type": "finding",
        "entity_id": "1",
        "details": {"decision": "CONFIRM"},
    }
    h = compute_hash(**args)
    assert h == compute_hash(**args)
    assert h != compute_hash(**{**args, "details": {"decision": "DISMISS"}})
    assert h != compute_hash(**{**args, "prev_hash": "1" * 64})
