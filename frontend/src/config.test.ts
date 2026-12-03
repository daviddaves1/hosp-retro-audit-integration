import { resolveConfig } from './config'

describe('resolveConfig', () => {
  it('em desenvolvimento usa o Keycloak local', () => {
    expect(resolveConfig({ DEV: true }, 'http://localhost:5173')).toEqual({
      oidcAuthority: 'http://localhost:8080/realms/hospaudit',
      oidcClientId: 'hospaudit-web',
      origin: 'http://localhost:5173',
    })
  })

  it('em produção usa a própria origem, pelo gateway', () => {
    expect(resolveConfig({ DEV: false }, 'https://hospaudit.example').oidcAuthority).toBe(
      'https://hospaudit.example/realms/hospaudit',
    )
  })

  it('build local, servido pelo gateway de dev, usa o Keycloak local', () => {
    expect(
      resolveConfig({ DEV: false, MODE: 'gateway-dev' }, 'https://localhost:8443').oidcAuthority,
    ).toBe('http://localhost:8080/realms/hospaudit')
  })

  it('aceita issuer e client explícitos', () => {
    const cfg = resolveConfig(
      { DEV: false, VITE_OIDC_AUTHORITY: 'https://idp/realms/x', VITE_OIDC_CLIENT_ID: 'web' },
      'https://app',
    )
    expect(cfg).toMatchObject({ oidcAuthority: 'https://idp/realms/x', oidcClientId: 'web' })
  })
})
