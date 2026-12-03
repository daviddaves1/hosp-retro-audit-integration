import { InMemoryWebStorage, UserManager, WebStorageStateStore } from 'oidc-client-ts'

import type { AppConfig } from '@/config'

export const CALLBACK_PATH = '/auth/callback'
export const SIGNED_OUT_PATH = '/saiu'

/**
 * Authorization Code + PKCE (S256) com o client público hospaudit-web.
 *
 * Tokens só em memória (InMemoryWebStorage): nada em localStorage. O sessionStorage guarda apenas o
 * estado temporário do redirecionamento (state e verificador do PKCE), apagado no retorno. Ao
 * recarregar a página o token some e o app volta ao Keycloak, que reconhece a sessão sem pedir senha.
 */
export function createUserManager(config: AppConfig): UserManager {
  return new UserManager({
    authority: config.oidcAuthority,
    client_id: config.oidcClientId,
    redirect_uri: `${config.origin}${CALLBACK_PATH}`,
    post_logout_redirect_uri: `${config.origin}${SIGNED_OUT_PATH}`,
    response_type: 'code',
    scope: 'openid profile',
    userStore: new WebStorageStateStore({ store: new InMemoryWebStorage() }),
    stateStore: new WebStorageStateStore({ store: window.sessionStorage }),
    automaticSilentRenew: true,
    loadUserInfo: false,
  })
}
