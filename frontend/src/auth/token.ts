/**
 * Leitura das claims do access token, só para montar a interface (menus e rotas).
 * Quem confere assinatura, emissor, audiência e papéis é a API: o frontend nunca decide acesso.
 */
export const ROLES = ['AUDITOR', 'GESTOR', 'HOSPITAL', 'OPERADORA'] as const
export type Role = (typeof ROLES)[number]

export interface Principal {
  username: string
  name: string
  roles: Role[]
  /** Só para o faturista (papel HOSPITAL): o hospital a que ele pertence. */
  hospitalCode: string | null
}

export function decodeJwtPayload(token: string): Record<string, unknown> {
  const part = token.split('.')[1]
  if (!part) throw new Error('token JWT malformado')
  const base64 = part.replace(/-/g, '+').replace(/_/g, '/')
  const padded = base64.padEnd(base64.length + ((4 - (base64.length % 4)) % 4), '=')
  const bytes = Uint8Array.from(atob(padded), (c) => c.charCodeAt(0))
  const payload: unknown = JSON.parse(new TextDecoder().decode(bytes))
  if (typeof payload !== 'object' || payload === null || Array.isArray(payload)) {
    throw new Error('token JWT malformado')
  }
  return payload as Record<string, unknown>
}

function asString(value: unknown): string | null {
  return typeof value === 'string' && value !== '' ? value : null
}

export function principalFromAccessToken(token: string): Principal {
  const claims = decodeJwtPayload(token)
  const realmAccess = claims.realm_access
  const rawRoles =
    typeof realmAccess === 'object' && realmAccess !== null && 'roles' in realmAccess
      ? realmAccess.roles
      : []
  const roles = Array.isArray(rawRoles) ? ROLES.filter((r) => rawRoles.some((x) => x === r)) : []
  const username = asString(claims.preferred_username) ?? asString(claims.sub) ?? 'usuário'
  return {
    username,
    name: asString(claims.name) ?? username,
    roles,
    hospitalCode: asString(claims.hospital_code),
  }
}

export function hasAnyRole(principal: Principal, allowed: readonly Role[]): boolean {
  return allowed.length === 0 || principal.roles.some((r) => allowed.includes(r))
}
