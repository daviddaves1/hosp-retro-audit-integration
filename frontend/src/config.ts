/**
 * Configuração do frontend. Não há segredo aqui: o client OIDC é público (PKCE).
 *
 * - Em desenvolvimento, o navegador fala direto com o Keycloak local (porta 8080).
 * - No gateway de dev (npm run build:local), também fala com o Keycloak local.
 * - Em produção, o frontend é servido pelo gateway na mesma origem da API e do Keycloak.
 */
export interface AppConfig {
  oidcAuthority: string
  oidcClientId: string
  origin: string
}

export function resolveConfig(
  env: Pick<ImportMetaEnv, 'VITE_OIDC_AUTHORITY' | 'VITE_OIDC_CLIENT_ID'> & {
    DEV: boolean
    MODE?: string
  },
  origin: string,
): AppConfig {
  // modo "gateway-dev" (npm run build:local): build servido pelo gateway de dev (https://localhost:8443), com o Keycloak local
  const fallbackAuthority =
    env.DEV || env.MODE === 'gateway-dev'
      ? 'http://localhost:8080/realms/hospaudit'
      : `${origin}/realms/hospaudit`
  return {
    oidcAuthority: env.VITE_OIDC_AUTHORITY ?? fallbackAuthority,
    oidcClientId: env.VITE_OIDC_CLIENT_ID ?? 'hospaudit-web',
    origin,
  }
}

export const config = resolveConfig(import.meta.env, window.location.origin)
