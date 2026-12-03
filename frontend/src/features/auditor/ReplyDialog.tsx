import { useState } from 'react'
import { toast } from 'sonner'

import type { ContestationDecision, Glosa } from '@/api/types'
import { ErrorAlert } from '@/components/common/ErrorAlert'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Field, FieldDescription, FieldError, FieldLabel } from '@/components/ui/field'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { formatMoney } from '@/lib/format'

import { useReplyContestation } from './api'
import { MAX_NOTE_LENGTH, MIN_NOTE_LENGTH } from './rules'

const TEXT: Record<ContestationDecision, { title: string; description: string; submit: string }> = {
  MAINTAIN: {
    title: 'Manter a glosa',
    description: 'O valor continua glosado. O hospital recebe a sua resposta na notificação.',
    submit: 'Manter glosa',
  },
  REVERSE: {
    title: 'Reverter a glosa',
    description: 'O valor volta a ser pago ao hospital. A decisão fica na trilha de auditoria.',
    submit: 'Reverter glosa',
  },
}

export function ReplyDialog({
  accountId,
  glosa,
  decision,
  onClose,
}: {
  accountId: string
  glosa: Glosa
  decision: ContestationDecision
  onClose: () => void
}) {
  const reply = useReplyContestation(accountId)
  const [text, setText] = useState('')
  const [submitted, setSubmitted] = useState(false)
  const trimmed = text.trim()
  const error =
    trimmed.length < MIN_NOTE_LENGTH
      ? `Escreva a resposta com pelo menos ${MIN_NOTE_LENGTH} caracteres.`
      : null
  const copy = TEXT[decision]

  const submit = () => {
    setSubmitted(true)
    if (error) return
    reply.mutate(
      { glosaId: glosa.id, body: { decision, reply: trimmed } },
      {
        onSuccess: () => {
          toast.success(
            decision === 'MAINTAIN'
              ? `Glosa de ${formatMoney(glosa.amount)} mantida.`
              : `Glosa de ${formatMoney(glosa.amount)} revertida.`,
          )
          onClose()
        },
      },
    )
  }

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>{copy.title}</DialogTitle>
          <DialogDescription>{copy.description}</DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
        >
          <Field data-invalid={submitted && error ? true : undefined}>
            <FieldLabel htmlFor="reply-text">Resposta ao hospital</FieldLabel>
            <Textarea
              id="reply-text"
              rows={5}
              maxLength={MAX_NOTE_LENGTH}
              value={text}
              onChange={(e) => {
                setText(e.target.value)
              }}
              aria-invalid={submitted && error ? true : undefined}
            />
            <FieldDescription>
              Responda ao argumento do hospital: o que foi conferido e por que a glosa{' '}
              {decision === 'MAINTAIN' ? 'continua' : 'cai'}.
            </FieldDescription>
            {submitted && error && <FieldError>{error}</FieldError>}
          </Field>
          {reply.isError && (
            <ErrorAlert error={reply.error} title="A resposta não foi registrada" />
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button
              type="submit"
              variant={decision === 'REVERSE' ? 'destructive' : 'default'}
              disabled={reply.isPending}
            >
              {reply.isPending && <Spinner data-icon="inline-start" />}
              {copy.submit}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
