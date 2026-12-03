"""Configuração do client ``hospaudit-web`` no realm de desenvolvimento (S1-BE-01, ADR-003).

O frontend é uma SPA: client público, só Authorization Code com PKCE S256, sem password grant,
token com a audiência da API e só os papéis das telas humanas.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
DEV_REALM = ROOT / "infra" / "keycloak" / "realm-hospaudit.json"
WEB_CLIENT = "hospaudit-web"


def _realm() -> dict[str, Any]:
    return json.loads(DEV_REALM.read_text(encoding="utf-8"))


def _client(realm: dict[str, Any], client_id: str) -> dict[str, Any]:
    matches = [c for c in realm["clients"] if c["clientId"] == client_id]
    assert len(matches) == 1, f"esperado exatamente um client {client_id}"
    return matches[0]


@pytest.fixture(scope="module")
def realm() -> dict[str, Any]:
    return _realm()


@pytest.fixture(scope="module")
def web(realm: dict[str, Any]) -> dict[str, Any]:
    return _client(realm, WEB_CLIENT)


def test_client_web_e_publico_e_so_usa_authorization_code(web: dict[str, Any]) -> None:
    assert web["enabled"] is True
    assert web["publicClient"] is True
    assert "secret" not in web
    assert web["standardFlowEnabled"] is True
    # Fluxos que não servem para navegador ficam desligados (password grant é só do hospaudit-cli).
    assert web["implicitFlowEnabled"] is False
    assert web["directAccessGrantsEnabled"] is False
    assert web["serviceAccountsEnabled"] is False
    assert web["attributes"]["oauth2.device.authorization.grant.enabled"] == "false"
    assert web["attributes"]["oidc.ciba.grant.enabled"] == "false"


def test_client_web_exige_pkce_s256(web: dict[str, Any]) -> None:
    assert web["attributes"]["pkce.code.challenge.method"] == "S256"


def test_token_do_client_web_tem_a_audiencia_da_api(realm: dict[str, Any], web: dict[str, Any]) -> None:
    def audience(client: dict[str, Any]) -> list[dict[str, Any]]:
        return [m for m in client["protocolMappers"] if m["protocolMapper"] == "oidc-audience-mapper"]

    mapper = audience(web)
    assert len(mapper) == 1
    assert mapper[0]["config"]["included.custom.audience"] == "hospaudit-api"
    assert mapper[0]["config"]["access.token.claim"] == "true"
    # Mesmo mapper do hospaudit-cli: a API valida a audiência igual para os dois.
    assert mapper == audience(_client(realm, "hospaudit-cli"))


def test_redirects_e_origens_so_do_ambiente_local(web: dict[str, Any]) -> None:
    allowed = ("http://localhost:5173", "https://localhost:8443")
    assert web["redirectUris"] == [f"{origin}/*" for origin in allowed]
    assert web["webOrigins"] == list(allowed)
    logout = web["attributes"]["post.logout.redirect.uris"].split("##")
    assert logout == [f"{origin}/*" for origin in allowed]
    for uri in [*web["redirectUris"], *web["webOrigins"], *logout]:
        assert uri not in ("*", "+", "/*"), "curinga aberto permite roubo do código de autorização"


def test_token_web_carrega_so_os_papeis_das_telas(realm: dict[str, Any], web: dict[str, Any]) -> None:
    # Sem "full scope": o token não leva OPERADORA (integração sistema a sistema) nem papéis padrão.
    assert web["fullScopeAllowed"] is False
    mappings = [m for m in realm.get("scopeMappings", []) if m.get("client") == WEB_CLIENT]
    assert len(mappings) == 1
    assert sorted(mappings[0]["roles"]) == ["AUDITOR", "GESTOR", "HOSPITAL"]
    realm_roles = {r["name"] for r in realm["roles"]["realm"]}
    assert set(mappings[0]["roles"]) <= realm_roles


def _user(realm: dict[str, Any], username: str) -> dict[str, Any]:
    matches = [u for u in realm["users"] if u["username"] == username]
    assert len(matches) == 1, f"esperado exatamente um usuário {username}"
    return matches[0]


def test_faturista_de_desenvolvimento_e_pessoa_do_hospital_a(realm: dict[str, Any]) -> None:
    faturista = _user(realm, "faturista1")
    assert faturista["realmRoles"] == ["HOSPITAL"]
    assert faturista["attributes"]["hospital_code"] == ["HOSP-A"]
    assert "serviceAccountClientId" not in faturista


def test_client_web_leva_o_hospital_code_do_usuario_para_o_token(web: dict[str, Any]) -> None:
    mappers = [m for m in web["protocolMappers"] if m["config"].get("claim.name") == "hospital_code"]
    assert len(mappers) == 1
    mapper = mappers[0]
    # Vem do atributo do usuário (não fixo no client, como nos clients dos sistemas)
    assert mapper["protocolMapper"] == "oidc-usermodel-attribute-mapper"
    assert mapper["config"]["user.attribute"] == "hospital_code"
    assert mapper["config"]["access.token.claim"] == "true"
    assert mapper["config"]["multivalued"] == "false"


def test_so_o_admin_altera_o_hospital_code(realm: dict[str, Any]) -> None:
    """Se o faturista editasse o próprio atributo, veria as contas de outro prestador."""
    providers = realm["components"]["org.keycloak.userprofile.UserProfileProvider"]
    assert len(providers) == 1
    profile = json.loads(providers[0]["config"]["kc.user.profile.config"][0])
    attrs = {a["name"]: a for a in profile["attributes"]}
    assert attrs["hospital_code"]["permissions"] == {"view": ["admin"], "edit": ["admin"]}
    # Atributos fora do perfil declarado não são aceitos (política padrão: desabilitada)
    assert "unmanagedAttributePolicy" not in profile
