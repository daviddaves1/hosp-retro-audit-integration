"""Pseudonimização de identificadores do beneficiário (LGPD, RNF04).

Usa HMAC-SHA256 com chave secreta (pepper): o mesmo número sempre gera o mesmo pseudônimo, o que
permite vincular conta, guia e contrato, mas o número original não pode ser recuperado nem testado
por força bruta sem a chave.
"""

from __future__ import annotations

import hashlib
import hmac
import re

from hospaudit.config import get_settings

_NON_ALNUM = re.compile(r"[^0-9A-Za-z]")


def normalize_identifier(value: str) -> str:
    return _NON_ALNUM.sub("", value).upper()


def pseudonymize(value: str, *, purpose: str) -> bytes:
    """Retorna o pseudônimo (32 bytes). ``purpose`` separa domínios (carteirinha ≠ prontuário)."""
    normalized = normalize_identifier(value)
    if not normalized:
        raise ValueError("identificador vazio")
    key = get_settings().key_bytes("pseudonymization_key")
    return hmac.new(key, f"{purpose}:{normalized}".encode(), hashlib.sha256).digest()


def card_hash(card_number: str) -> bytes:
    return pseudonymize(card_number, purpose="card")


def patient_ref_hash(patient_ref: str) -> bytes:
    return pseudonymize(patient_ref, purpose="patient")


def last4(value: str) -> str:
    normalized = normalize_identifier(value)
    return normalized[-4:].rjust(4, "*")
