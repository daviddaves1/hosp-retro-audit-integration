/**
 * Configuração do frontend. Não há segredo aqui: o client OIDC é público (PKCE).
 *
 * - Em desenvolvimento, o navegador fala direto com o Keycloak local (porta 8080).
 * - Em produção, o frontend é servido pelo gateway na mesma origem da API e do Keycloak.
 */
export interface AppConfig {
  oidcAuthority: string
  oidcClientId: string
  origin: string
}

export function resolveConfig(
  env: Pick<ImportMetaEnv, 'VITE_OIDC_AUTHORITY' | 'VITE_OIDC_CLIENT_ID'> & { DEV: boolean },
  origin: string,
): AppConfig {
  const fallbackAuthority = env.DEV
    ? 'http://localhost:8080/realms/hospaudit'
    : `${origin}/realms/hospaudit`
  return {
    oidcAuthority: env.VITE_OIDC_AUTHORITY ?? fallbackAuthority,
    oidcClientId: env.VITE_OIDC_CLIENT_ID ?? 'hospaudit-web',
    origin,
  }
}

export const config = resolveConfig(import.meta.env, window.location.origin)
