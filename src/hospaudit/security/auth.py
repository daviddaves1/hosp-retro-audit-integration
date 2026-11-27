"""Autenticação OAuth2/OIDC (JWT do Keycloak) e autorização por perfil (RBAC — RNF05).

- Somente algoritmos assimétricos são aceitos (sem ``none``/HS256), com emissor, audiência e
  expiração obrigatórios.
- Sistemas (hospital e operadora) usam client credentials. Opcionalmente, a identidade do token é
  amarrada ao certificado de cliente verificado pelo gateway mTLS (RNF02).
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Annotated, Any, Protocol

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from hospaudit.config import Settings, get_settings
from hospaudit.domain.enums import Role

logger = logging.getLogger(__name__)

CLIENT_VERIFY_HEADER = "x-ssl-client-verify"
CLIENT_CN_HEADER = "x-ssl-client-cn"

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    subject: str
    actor: str
    roles: frozenset[Role]
    hospital_code: str | None = None
    claims: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    def has(self, *roles: Role) -> bool:
        return bool(self.roles.intersection(roles))

    @property
    def role_names(self) -> list[str]:
        return sorted(r.value for r in self.roles)


class KeyResolver(Protocol):
    def __call__(self, token: str) -> Any: ...


class TokenVerifier:
    def __init__(self, settings: Settings, key_resolver: KeyResolver | None = None) -> None:
        self._settings = settings
        if key_resolver is None:
            client = jwt.PyJWKClient(
                settings.jwks_url, cache_keys=True, lifespan=settings.oidc_jwks_cache_seconds, timeout=5
            )

            def _resolve(token: str) -> Any:
                return client.get_signing_key_from_jwt(token).key

            key_resolver = _resolve
        self._resolve_key = key_resolver

    def verify(self, token: str) -> dict[str, Any]:
        header = jwt.get_unverified_header(token)
        if header.get("alg") not in self._settings.oidc_allowed_algorithms:
            raise jwt.InvalidAlgorithmError("algoritmo não permitido")
        key = self._resolve_key(token)
        return jwt.decode(
            token,
            key=key,
            algorithms=self._settings.oidc_allowed_algorithms,
            audience=self._settings.oidc_audience,
            issuer=self._settings.oidc_issuer,
            options={"require": ["exp", "iat", "iss", "sub", "aud"]},
            leeway=30,
        )


@lru_cache
def _default_verifier() -> TokenVerifier:
    return TokenVerifier(get_settings())


def get_token_verifier() -> TokenVerifier:
    return _default_verifier()


def _extract_roles(claims: dict[str, Any]) -> frozenset[Role]:
    raw: set[str] = set(claims.get("realm_access", {}).get("roles", []) or [])
    raw.update(claims.get("roles", []) or [])
    known = {r.value for r in Role}
    return frozenset(Role(r) for r in raw if r in known)


def _unauthorized(detail: str = "credenciais inválidas") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail=detail, headers={"WWW-Authenticate": "Bearer"}
    )


def _check_client_cert_binding(request: Request, principal: Principal, settings: Settings) -> None:
    """Exige que sistemas venham pelo gateway mTLS e que o CN do certificado bata com o token."""
    if not settings.require_client_cert_binding or not principal.has(Role.HOSPITAL, Role.OPERADORA):
        return
    if request.headers.get(CLIENT_VERIFY_HEADER) != "SUCCESS":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "certificado de cliente obrigatório")
    expected = principal.hospital_code if principal.has(Role.HOSPITAL) else principal.claims.get("azp")
    if not expected or request.headers.get(CLIENT_CN_HEADER) != expected:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "certificado não corresponde à identidade do token")


def get_principal(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_token_verifier)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Principal:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("token ausente")
    try:
        claims = verifier.verify(credentials.credentials)
    except jwt.PyJWTError as exc:
        logger.info("token rejeitado: %s", type(exc).__name__)
        raise _unauthorized() from exc
    except Exception as exc:  # falha ao obter JWKS etc.: não vaza detalhes
        logger.warning("falha ao validar token: %s", type(exc).__name__)
        raise _unauthorized() from exc

    roles = _extract_roles(claims)
    hospital_code = claims.get(settings.hospital_claim)
    if Role.HOSPITAL in roles and not hospital_code:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "token de hospital sem identificação do prestador")
    actor = str(claims.get("preferred_username") or claims.get("azp") or claims["sub"])[:128]
    principal = Principal(
        subject=str(claims["sub"]),
        actor=actor,
        roles=roles,
        hospital_code=str(hospital_code) if hospital_code else None,
        claims=claims,
    )
    _check_client_cert_binding(request, principal, settings)
    request.state.principal = principal
    return principal


def require_roles(*roles: Role) -> Callable[..., Principal]:
    """Dependência que exige ao menos um dos perfis informados."""

    def _dep(principal: Annotated[Principal, Depends(get_principal)]) -> Principal:
        if not principal.has(*roles):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "perfil sem permissão para esta operação")
        return principal

    return _dep


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
HospitalPrincipal = Annotated[Principal, Depends(require_roles(Role.HOSPITAL))]
AuditorPrincipal = Annotated[Principal, Depends(require_roles(Role.AUDITOR))]
GestorPrincipal = Annotated[Principal, Depends(require_roles(Role.GESTOR))]
AuditorOrGestorPrincipal = Annotated[Principal, Depends(require_roles(Role.AUDITOR, Role.GESTOR))]
OperadoraPrincipal = Annotated[Principal, Depends(require_roles(Role.OPERADORA))]
