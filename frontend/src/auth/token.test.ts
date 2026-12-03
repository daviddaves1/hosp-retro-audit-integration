import { fakeJwt } from '@/test/jwt'

import { decodeJwtPayload, hasAnyRole, principalFromAccessToken } from './token'

describe('principalFromAccessToken', () => {
  it('lê nome com acento, papéis conhecidos e o hospital do faturista', () => {
    const token = fakeJwt({
      sub: 'abc',
      preferred_username: 'faturista1',
      name: 'Joana Conceição',
      hospital_code: 'HOSP-A',
      realm_access: { roles: ['HOSPITAL', 'default-roles-hospaudit', 'offline_access'] },
    })
    expect(principalFromAccessToken(token)).toEqual({
      username: 'faturista1',
      name: 'Joana Conceição',
      roles: ['HOSPITAL'],
      hospitalCode: 'HOSP-A',
    })
  })

  it('sem papéis nem nome usa o sub e nenhum papel', () => {
    const principal = principalFromAccessToken(fakeJwt({ sub: 'u-1', realm_access: 'x' }))
    expect(principal).toMatchObject({ username: 'u-1', name: 'u-1', roles: [], hospitalCode: null })
  })

  it('mantém a ordem canônica dos papéis', () => {
    const token = fakeJwt({ sub: 'g', realm_access: { roles: ['GESTOR', 'AUDITOR'] } })
    expect(principalFromAccessToken(token).roles).toEqual(['AUDITOR', 'GESTOR'])
  })
})

describe('decodeJwtPayload', () => {
  it.each(['sem-pontos', 'a.!!!.c', `a.${btoa('[1,2]')}.c`])('recusa token malformado: %s', (t) => {
    expect(() => decodeJwtPayload(t)).toThrow()
  })
})

describe('hasAnyRole', () => {
  const auditor = { username: 'a', name: 'a', roles: ['AUDITOR' as const], hospitalCode: null }
  it('libera quando a lista está vazia ou há interseção', () => {
    expect(hasAnyRole(auditor, [])).toBe(true)
    expect(hasAnyRole(auditor, ['AUDITOR', 'GESTOR'])).toBe(true)
    expect(hasAnyRole(auditor, ['GESTOR'])).toBe(false)
  })
})
