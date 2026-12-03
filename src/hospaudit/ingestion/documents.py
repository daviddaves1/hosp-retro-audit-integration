"""Recebimento seguro de arquivos (documentos de suporte e anexos de contestação)."""

from __future__ import annotations

import hashlib
import re
import uuid

from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.enums import AttachmentKind
from hospaudit.domain.models import Attachment
from hospaudit.errors import DomainError, NotFound
from hospaudit.security import crypto

# Tipo real detectado pelos primeiros bytes — o Content-Type declarado pelo cliente não é confiável.
_MAGIC: list[tuple[bytes, str]] = [
    (b"%PDF-", "application/pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
]
_SAFE_NAME = re.compile(r"[^0-9A-Za-zÀ-ÿ._\- ]")


def sniff_content_type(data: bytes) -> str | None:
    for magic, content_type in _MAGIC:
        if data.startswith(magic):
            return content_type
    return None


def sanitize_filename(name: str | None) -> str:
    base = (name or "arquivo").replace("\\", "/").rsplit("/", 1)[-1]
    cleaned = _SAFE_NAME.sub("_", base).strip(" .") or "arquivo"
    return cleaned[:200]


def store_attachment(
    session: Session,
    *,
    account_id: uuid.UUID,
    kind: AttachmentKind,
    filename: str | None,
    data: bytes,
    uploaded_by: str,
    contestation_id: uuid.UUID | None = None,
) -> Attachment:
    settings = get_settings()
    if not data:
        raise DomainError("arquivo vazio")
    if len(data) > settings.max_attachment_bytes:
        raise DomainError(f"arquivo maior que {settings.max_attachment_bytes // (1024 * 1024)} MB")
    content_type = sniff_content_type(data)
    if content_type is None:
        raise DomainError("tipo de arquivo não permitido (aceitos: PDF, PNG, JPEG)")
    attachment_id = uuid.uuid4()
    attachment = Attachment(
        id=attachment_id,
        account_id=account_id,
        contestation_id=contestation_id,
        kind=kind,
        filename=sanitize_filename(filename),
        content_type=content_type,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        data_enc=crypto.encrypt(data, context=f"attachment:{account_id}:{attachment_id}"),
        uploaded_by=uploaded_by,
    )
    session.add(attachment)
    session.flush()
    return attachment


def read_attachment(
    session: Session, *, account_id: uuid.UUID, attachment_id: uuid.UUID
) -> tuple[Attachment, bytes]:
    attachment = session.get(Attachment, attachment_id)
    if attachment is None or attachment.account_id != account_id:
        raise NotFound("documento não encontrado")
    data = crypto.decrypt(attachment.data_enc, context=f"attachment:{account_id}:{attachment_id}")
    return attachment, data
