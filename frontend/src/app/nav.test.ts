import type { Principal, Role } from '@/auth/token'

import { homeFor, navFor } from './nav'

const user = (...roles: Role[]): Principal => ({
  username: 'u',
  name: 'u',
  roles,
  hospitalCode: null,
})

describe('menu por perfil', () => {
  it('auditor vê a fila, os alertas e as regras', () => {
    expect(navFor(user('AUDITOR')).map((i) => i.path)).toEqual([
      '/auditoria/fila',
      '/auditoria/alertas',
      '/regras',
    ])
    expect(homeFor(user('AUDITOR'))).toBe('/auditoria/fila')
  })

  it('faturista vê só o portal do prestador', () => {
    expect(navFor(user('HOSPITAL')).map((i) => i.path)).toEqual([
      '/prestador/contas',
      '/prestador/notificacoes',
    ])
  })

  it('auditor e gestor juntos veem a união, sem repetir Regras', () => {
    const paths = navFor(user('AUDITOR', 'GESTOR')).map((i) => i.path)
    expect(paths.filter((p) => p === '/regras')).toHaveLength(1)
    expect(paths).toContain('/gestao/indicadores')
  })

  it('operadora não tem tela', () => {
    expect(navFor(user('OPERADORA'))).toEqual([])
    expect(homeFor(user('OPERADORA'))).toBeNull()
  })
})
