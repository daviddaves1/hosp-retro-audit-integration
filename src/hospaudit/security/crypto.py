"""Criptografia em repouso para anexos e segredos (AES-256-GCM — RNF02).

Formato: ``b"v1" | len(kid) | kid | nonce(12) | ciphertext+tag``. O ``context`` (por exemplo, o id
da conta) entra como dado associado: um blob copiado para outra conta não decifra.
"""

from __future__ import annotations

import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from hospaudit.config import get_settings

_VERSION = b"v1"


class DecryptionError(Exception):
    pass


def encrypt(plaintext: bytes, *, context: str) -> bytes:
    settings = get_settings()
    kid = settings.encryption_key_id.encode()
    if len(kid) > 255:
        raise ValueError("id de chave muito longo")
    nonce = os.urandom(12)
    ct = AESGCM(settings.key_bytes("encryption_key")).encrypt(nonce, plaintext, context.encode())
    return _VERSION + bytes([len(kid)]) + kid + nonce + ct


def decrypt(blob: bytes, *, context: str) -> bytes:
    settings = get_settings()
    if not blob.startswith(_VERSION):
        raise DecryptionError("formato desconhecido")
    kid_len = blob[2]
    kid = blob[3 : 3 + kid_len].decode()
    if kid != settings.encryption_key_id:
        # Rotação: aqui entraria a busca da chave antiga pelo kid (ex.: no cofre de segredos).
        raise DecryptionError("chave de criptografia não disponível")
    offset = 3 + kid_len
    nonce, ct = blob[offset : offset + 12], blob[offset + 12 :]
    try:
        return AESGCM(settings.key_bytes("encryption_key")).decrypt(nonce, ct, context.encode())
    except Exception as exc:
        raise DecryptionError("falha de integridade ao decifrar") from exc
