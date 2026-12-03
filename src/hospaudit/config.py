"""Configuração da aplicação, lida exclusivamente de variáveis de ambiente.

Nenhum segredo tem valor padrão fora do perfil de desenvolvimento/teste: em produção a aplicação
recusa subir se uma chave estiver ausente ou fraca.
"""

from __future__ import annotations

import base64
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="HOSPAUDIT_", env_file=None, extra="ignore", hide_input_in_errors=True
    )

    environment: Literal["development", "test", "staging", "production"] = "development"

    # Sem valor padrão: a URL carrega a senha do banco e vem sempre do ambiente (compose, .env ou
    # secret do servidor). SecretStr evita que ela apareça em repr/logs.
    database_url: SecretStr | None = Field(
        default=None,
        description="URL SQLAlchemy do PostgreSQL usado pela aplicação (usuário só com DML).",
    )

    # --- OAuth2 / OIDC (Keycloak) -------------------------------------------------------------
    oidc_issuer: str = "http://localhost:8080/realms/hospaudit"
    oidc_audience: str = "hospaudit-api"
    oidc_jwks_url: str | None = None  # padrão: <issuer>/protocol/openid-connect/certs
    oidc_jwks_cache_seconds: int = 300
    oidc_allowed_algorithms: list[str] = ["RS256", "ES256"]
    hospital_claim: str = "hospital_code"
    # Client público da interface web: tokens com este ``azp`` são de pessoas, nunca de sistemas.
    oidc_web_client_id: str = "hospaudit-web"

    # --- mTLS na borda --------------------------------------------------------------------------
    # Quando ativo, chamadas de sistemas (hospital/operadora) precisam chegar pelo gateway com
    # certificado de cliente verificado, e o CN do certificado deve bater com a identidade do token.
    require_client_cert_binding: bool = False

    # --- Chaves (base64, 32 bytes) ---------------------------------------------------------------
    pseudonymization_key: SecretStr = SecretStr("")
    encryption_key: SecretStr = SecretStr("")
    # Chave do encadeamento da trilha (HMAC): quem tem acesso só ao banco não consegue recalcular a cadeia.
    audit_chain_key: SecretStr = SecretStr("")
    encryption_key_id: str = "k1"

    # --- Regras operacionais ---------------------------------------------------------------------
    default_payment_deadline_days: int = 30
    deadline_alert_days: int = 3
    max_attachment_bytes: int = 10 * 1024 * 1024
    max_items_per_account: int = 2000
    anomaly_min_samples: int = 5
    anomaly_factor: float = 1.5
    # IA de custo-efetividade (S2-IA-03): item com preço >= razão × alternativa equivalente e
    # economia potencial >= mínimo
    ai_cost_ratio: float = Field(default=2.0, gt=1)
    ai_cost_min_saving: Decimal = Field(default=Decimal("300"), ge=0)
    # IA de fase da cirurgia (S2-IA-04): item raro na fase (fatia do histórico) e custo da fase acima
    # de mediana + k × MAD e de fator × mediana; histórico limitado às contas mais recentes
    ai_phase_rare_share: float = Field(default=0.1, gt=0, lt=1)
    ai_phase_cost_mad_k: float = Field(default=3.5, gt=0)
    ai_phase_cost_min_factor: float = Field(default=1.5, gt=1)
    ai_phase_history_limit: int = Field(default=200, ge=1)

    # --- Fila / contingência ---------------------------------------------------------------------
    job_max_attempts: int = 8
    job_backoff_base_seconds: int = 15
    job_lock_seconds: int = 120
    worker_poll_seconds: float = 2.0
    deadline_scan_interval_seconds: int = 3600

    # --- Webhooks ---------------------------------------------------------------------------------
    webhook_timeout_seconds: float = 5.0
    allow_private_webhook_targets: bool = False
    allow_http_webhooks: bool = False

    # --- Observabilidade (Prometheus) ----------------------------------------------------------
    # /metrics da API só é alcançável pela rede interna (o gateway não encaminha essa rota).
    metrics_enabled: bool = True
    # Porta do /metrics do worker na rede interna; 0 desliga.
    worker_metrics_port: int = Field(default=9101, ge=0, le=65535)

    enable_docs: bool = True
    cors_allowed_origins: list[str] = []

    @field_validator("oidc_issuer")
    @classmethod
    def _strip_issuer(cls, v: str) -> str:
        return v.rstrip("/")

    @property
    def jwks_url(self) -> str:
        return self.oidc_jwks_url or f"{self.oidc_issuer}/protocol/openid-connect/certs"

    @property
    def is_production_like(self) -> bool:
        return self.environment in ("staging", "production")

    @model_validator(mode="after")
    def _check_keys(self) -> Settings:
        for name in ("pseudonymization_key", "encryption_key", "audit_chain_key"):
            raw = getattr(self, name).get_secret_value()
            if not raw:
                if self.is_production_like:
                    raise ValueError(f"HOSPAUDIT_{name.upper()} é obrigatória em {self.environment}")
                continue
            try:
                decoded = base64.b64decode(raw, validate=True)
            except ValueError as exc:
                raise ValueError(f"HOSPAUDIT_{name.upper()} deve ser base64") from exc
            if len(decoded) != 32:
                raise ValueError(f"HOSPAUDIT_{name.upper()} deve ter 32 bytes (256 bits)")
        if self.is_production_like:
            if self.database_url is None:
                raise ValueError(f"HOSPAUDIT_DATABASE_URL é obrigatória em {self.environment}")
            if self.allow_private_webhook_targets or self.allow_http_webhooks:
                raise ValueError("webhooks HTTP ou para redes privadas não são permitidos em produção")
            if not self.oidc_issuer.startswith("https://"):
                raise ValueError("o emissor OIDC deve usar HTTPS em produção")
        return self

    def key_bytes(self, name: Literal["pseudonymization_key", "encryption_key", "audit_chain_key"]) -> bytes:
        raw = getattr(self, name).get_secret_value()
        if raw:
            return base64.b64decode(raw)
        # Somente development/test chegam aqui (validado acima). Chave derivada e fixa para
        # que testes sejam determinísticos; nunca usada fora desses perfis.
        return (name.encode() * 4)[:32]


@lru_cache
def get_settings() -> Settings:
    return Settings()
