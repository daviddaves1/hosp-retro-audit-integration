import { CircleAlertIcon } from 'lucide-react'

import { ApiError } from '@/api/errors'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'

/** Erro da API mostrado com título e detalhe do problem+json (nada de detalhe interno). */
export function ErrorAlert({ error, title }: { error: unknown; title?: string }) {
  const api = error instanceof ApiError ? error : null
  return (
    <Alert variant="destructive">
      <CircleAlertIcon aria-hidden />
      <AlertTitle>{title ?? api?.title ?? 'Algo deu errado'}</AlertTitle>
      <AlertDescription>
        {title && api ? <p>{api.title}</p> : null}
        {api?.detail ? <p>{api.detail}</p> : null}
        {api?.fieldErrors.map((f) => (
          <p key={`${f.field}:${f.message}`}>
            {f.field ? `${f.field}: ` : ''}
            {f.message}
          </p>
        ))}
        {!api && <p>Tente de novo em instantes.</p>}
      </AlertDescription>
    </Alert>
  )
}
