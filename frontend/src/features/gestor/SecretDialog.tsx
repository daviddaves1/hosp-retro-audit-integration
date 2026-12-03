import { CopyIcon, TriangleAlertIcon } from 'lucide-react'
import { toast } from 'sonner'

import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Field, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'

/**
 * Mostra o segredo do webhook uma única vez. A tela não guarda o valor: ao fechar, quem abriu
 * descarta a resposta da API (mutation.reset()) e ele só existe no cofre do hospital.
 */
export function SecretDialog({
  code,
  secret,
  onClose,
}: {
  code: string
  secret: string
  onClose: () => void
}) {
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Segredo do webhook de {code}</DialogTitle>
          <DialogDescription>
            O hospital usa este segredo para conferir a assinatura (HMAC) das notificações.
          </DialogDescription>
        </DialogHeader>
        <Alert variant="destructive">
          <TriangleAlertIcon aria-hidden />
          <AlertTitle>Ele não aparece de novo</AlertTitle>
          <AlertDescription>
            Entregue ao hospital por um canal seguro agora. Se perder, rotacione o segredo.
          </AlertDescription>
        </Alert>
        <Field>
          <FieldLabel htmlFor="webhook-secret">Segredo</FieldLabel>
          <div className="flex gap-2">
            <Input
              id="webhook-secret"
              readOnly
              value={secret}
              className="font-mono text-xs"
              autoComplete="off"
              spellCheck={false}
              onFocus={(e) => {
                e.target.select()
              }}
            />
            <Button
              type="button"
              variant="outline"
              aria-label="Copiar o segredo"
              onClick={() => {
                navigator.clipboard.writeText(secret).then(
                  () => toast.success('Segredo copiado.'),
                  () => toast.error('Não foi possível copiar; selecione e copie manualmente.'),
                )
              }}
            >
              <CopyIcon />
            </Button>
          </div>
        </Field>
        <DialogFooter>
          <Button onClick={onClose}>Já guardei</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
