/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Issuer OIDC. Padrão: Keycloak local em dev; em produção, a própria origem (pelo gateway). */
  readonly VITE_OIDC_AUTHORITY?: string
  /** Client público do Keycloak. Padrão: hospaudit-web. */
  readonly VITE_OIDC_CLIENT_ID?: string
}

interface ImportMeta {
  readonly env: ImportMetaEnv
}
