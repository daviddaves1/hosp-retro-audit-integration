"""Chamadas de saída para sistemas dos hospitais (webhooks).

- Assinatura HMAC-SHA256 com timestamp: o hospital confere origem e integridade e descarta replays.
- Proteção contra SSRF: só HTTPS e só destinos públicos, salvo liberação explícita em desenvolvimento.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import secrets
import socket
from urllib.parse import urlsplit

from hospaudit.config import Settings

SIGNATURE_HEADER = "X-HospAudit-Signature"
TIMESTAMP_HEADER = "X-HospAudit-Timestamp"


class UnsafeWebhookTarget(ValueError):
    pass


def generate_webhook_secret() -> str:
    return secrets.token_urlsafe(32)


def sign(secret: str, timestamp: int, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def verify_signature(secret: str, timestamp: int, body: bytes, signature: str) -> bool:
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


def _is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    # is_global é uma lista de permissão (exclui privados, CGNAT 100.64/10, loopback, link-local...)
    return ip.is_global and not ip.is_multicast


def validate_webhook_url(url: str, settings: Settings, *, resolve: bool = True) -> None:
    parts = urlsplit(url)
    allowed_schemes = {"https", "http"} if settings.allow_http_webhooks else {"https"}
    if parts.scheme not in allowed_schemes:
        raise UnsafeWebhookTarget("o webhook deve usar HTTPS")
    if not parts.hostname or parts.username or parts.password:
        raise UnsafeWebhookTarget("URL de webhook inválida")
    if settings.allow_private_webhook_targets or not resolve:
        return
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeWebhookTarget("host do webhook não resolve") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not _is_public(ip):
            raise UnsafeWebhookTarget("o webhook aponta para um endereço não público")
