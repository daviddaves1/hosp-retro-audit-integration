/** Monta um JWT de teste (sem assinatura válida: o frontend não confere assinatura, só a API). */
export function fakeJwt(claims: Record<string, unknown>): string {
  const encode = (value: unknown) => {
    const bytes = new TextEncoder().encode(JSON.stringify(value))
    return btoa(String.fromCharCode(...bytes))
      .replace(/\+/g, '-')
      .replace(/\//g, '_')
      .replace(/=+$/, '')
  }
  return `${encode({ alg: 'RS256', typ: 'JWT' })}.${encode(claims)}.assinatura`
}
