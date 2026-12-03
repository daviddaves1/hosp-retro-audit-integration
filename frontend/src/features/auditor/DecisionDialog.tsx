import { useState } from 'react'
import { toast } from 'sonner'

import type { Finding, FindingDecisionIn, GlosaType } from '@/api/types'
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
import { Field, FieldDescription, FieldError, FieldGroup, FieldLabel } from '@/components/ui/field'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { Textarea } from '@/components/ui/textarea'
import { GLOSA_TYPE } from '@/domain/labels'
import { formatMoney } from '@/lib/format'
import { moneyToInput, parseMoneyInput } from '@/lib/money'

import { useDecideFinding } from './api'
import { MAX_NOTE_LENGTH, MIN_NOTE_LENGTH } from './rules'

export type Decision = FindingDecisionIn['decision']

export function DecisionDialog({
  accountId,
  finding,
  decision,
  onClose,
}: {
  accountId: string
  finding: Finding
  decision: Decision
  onClose: () => void
}) {
  const decide = useDecideFinding(accountId)
  const confirming = decision === 'CONFIRM'
  const [note, setNote] = useState('')
  const [amountText, setAmountText] = useState(moneyToInput(finding.suggested_amount))
  const [glosaType, setGlosaType] = useState<GlosaType>(finding.glosa_type)
  const [submitted, setSubmitted] = useState(false)

  const trimmed = note.trim()
  const noteError =
    trimmed.length < MIN_NOTE_LENGTH
      ? `Escreva a justificativa com pelo menos ${MIN_NOTE_LENGTH} caracteres.`
      : null
  const amount = parseMoneyInput(amountText)
  const amountError = confirming && amount === null ? 'Informe um valor maior que zero.' : null

  const submit = () => {
    setSubmitted(true)
    if (noteError || amountError) return
    const body: FindingDecisionIn = { decision, note: trimmed }
    if (confirming && amount !== null && amount !== Number(finding.suggested_amount).toFixed(2)) {
      body.amount = amount
    }
    if (confirming && glosaType !== finding.glosa_type) body.glosa_type = glosaType
    decide.mutate(
      { findingId: finding.id, body },
      {
        onSuccess: () => {
          toast.success(
            confirming
              ? `Ocorrência confirmada: glosa de ${formatMoney(body.amount ?? finding.suggested_amount)}.`
              : 'Ocorrência descartada.',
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
          <DialogTitle>{confirming ? 'Confirmar ocorrência' : 'Descartar ocorrência'}</DialogTitle>
          <DialogDescription>
            {confirming
              ? 'A confirmação cria a glosa, que o hospital poderá aceitar ou contestar.'
              : 'A ocorrência será descartada sem glosa. A justificativa fica na trilha de auditoria.'}
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
          className="flex flex-col gap-4"
        >
          <p className="rounded-md bg-muted p-3 text-sm">{finding.message}</p>
          <FieldGroup>
            {confirming && (
              <>
                <Field data-invalid={submitted && amountError ? true : undefined}>
                  <FieldLabel htmlFor="decision-amount">Valor da glosa (R$)</FieldLabel>
                  <Input
                    id="decision-amount"
                    inputMode="decimal"
                    value={amountText}
                    onChange={(e) => {
                      setAmountText(e.target.value)
                    }}
                    aria-invalid={submitted && amountError ? true : undefined}
                  />
                  <FieldDescription>
                    Sugerido: {formatMoney(finding.suggested_amount)}. A glosa nunca passa do saldo
                    do item.
                  </FieldDescription>
                  {submitted && amountError && <FieldError>{amountError}</FieldError>}
                </Field>
                <Field>
                  <FieldLabel htmlFor="decision-type">Tipo da glosa</FieldLabel>
                  <Select
                    value={glosaType}
                    onValueChange={(value) => {
                      setGlosaType(value as GlosaType)
                    }}
                  >
                    <SelectTrigger id="decision-type">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectGroup>
                        {(Object.keys(GLOSA_TYPE) as GlosaType[]).map((t) => (
                          <SelectItem key={t} value={t}>
                            {GLOSA_TYPE[t]}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    </SelectContent>
                  </Select>
                </Field>
              </>
            )}
            <Field data-invalid={submitted && noteError ? true : undefined}>
              <FieldLabel htmlFor="decision-note">Justificativa</FieldLabel>
              <Textarea
                id="decision-note"
                value={note}
                maxLength={MAX_NOTE_LENGTH}
                rows={4}
                onChange={(e) => {
                  setNote(e.target.value)
                }}
                aria-invalid={submitted && noteError ? true : undefined}
              />
              <FieldDescription>
                Ex.: o que foi conferido no relatório cirúrgico, na prescrição ou na evolução.
              </FieldDescription>
              {submitted && noteError && <FieldError>{noteError}</FieldError>}
            </Field>
          </FieldGroup>
          {decide.isError && (
            <ErrorAlert error={decide.error} title="A decisão não foi registrada" />
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button
              type="submit"
              variant={confirming ? 'default' : 'destructive'}
              disabled={decide.isPending}
            >
              {decide.isPending && <Spinner data-icon="inline-start" />}
              {confirming ? 'Confirmar e glosar' : 'Descartar'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
