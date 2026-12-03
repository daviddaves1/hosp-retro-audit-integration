/**
 * Entrega um conteúdo como arquivo para o usuário salvar. O conteúdo fica só num blob temporário,
 * liberado logo depois do clique (nada vai para o armazenamento do navegador).
 */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob)
  try {
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    link.rel = 'noopener'
    link.click()
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Nome de arquivo seguro a partir de um identificador vindo da API. */
export function safeFilename(name: string): string {
  return name.replace(/[^0-9A-Za-z._-]+/g, '_').slice(0, 80) || 'arquivo'
}
