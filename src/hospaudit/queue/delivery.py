"""Entrega das notificações por webhook, com assinatura e repetição automática (RF15 / RF22)."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from hospaudit.config import get_settings
from hospaudit.domain.models import Hospital, Notification
from hospaudit.queue.jobs import SafeJobError
from hospaudit.security import crypto
from hospaudit.security.outbound import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign, validate_webhook_url


class DeliveryError(SafeJobError):
    pass


def deliver(session: Session, notification_id: uuid.UUID, client: httpx.Client | None = None) -> None:
    notification = session.get(Notification, notification_id)
    if notification is None or notification.delivered_at is not None:
        return
    hospital = session.get(Hospital, notification.hospital_id)
    if hospital is None or not hospital.webhook_url or not hospital.webhook_secret_enc:
        return  # sem webhook: o hospital consulta /provider/notifications
    if not hospital.active:
        raise DeliveryError("prestador inativo; nova tentativa mais tarde")
    settings = get_settings()
    validate_webhook_url(hospital.webhook_url, settings)
    secret = crypto.decrypt(hospital.webhook_secret_enc, context=f"webhook:{hospital.code}").decode()
    body = json.dumps({"id": str(notification.id), **notification.payload}, separators=(",", ":")).encode()
    timestamp = int(time.time())
    headers = {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(timestamp),
        SIGNATURE_HEADER: sign(secret, timestamp, body),
        "User-Agent": "hospaudit-webhook/1",
    }
    own_client = client is None
    http = client or httpx.Client(timeout=settings.webhook_timeout_seconds, follow_redirects=False)
    try:
        response = http.post(hospital.webhook_url, content=body, headers=headers)
    except httpx.HTTPError as exc:
        raise DeliveryError(f"falha de rede ao entregar webhook: {type(exc).__name__}") from exc
    finally:
        if own_client:
            http.close()
    if not 200 <= response.status_code < 300:
        raise DeliveryError(f"webhook respondeu {response.status_code}")
    notification.delivered_at = datetime.now(UTC)
