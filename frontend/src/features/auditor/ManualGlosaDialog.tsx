import { useState } from 'react'
import { toast } from 'sonner'

import type { AccountDetail, GlosaType, ManualGlosaIn } from '@/api/types'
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
import { parseMoneyInput } from '@/lib/money'

import { useManualGlosa } from './api'
import { MAX_NOTE_LENGTH, MIN_NOTE_LENGTH } from './rules'

const WHOLE_ACCOUNT = 'CONTA'

export function ManualGlosaDialog({
  account,
  onClose,
}: {
  account: AccountDetail
  onClose: () => void
}) {
  const create = useManualGlosa(account.id)
  const [itemId, setItemId] = useState(WHOLE_ACCOUNT)
  const [amountText, setAmountText] = useState('')
  const [glosaType, setGlosaType] = useState<GlosaType | ''>('')
  const [reason, setReason] = useState('')
  const [submitted, setSubmitted] = useState(false)

  const amount = parseMoneyInput(amountText)
  const errors = {
    amount: amount === null ? 'Informe um valor maior que zero.' : null,
    glosaType: glosaType === '' ? 'Escolha o tipo da glosa.' : null,
    reason:
      reason.trim().length < MIN_NOTE_LENGTH
        ? `Escreva o motivo com pelo menos ${MIN_NOTE_LENGTH} caracteres.`
        : null,
  }
  const show = (key: keyof typeof errors) => (submitted ? errors[key] : null)

  const submit = () => {
    setSubmitted(true)
    if (amount === null || glosaType === '' || errors.reason) return
    const body: ManualGlosaIn = {
      amount,
      glosa_type: glosaType,
      reason: reason.trim(),
      item_id: itemId === WHOLE_ACCOUNT ? null : itemId,
    }
    create.mutate(body, {
      onSuccess: (glosa) => {
        toast.success(`Glosa manual de ${formatMoney(glosa?.amount ?? amount)} criada.`)
        onClose()
      },
    })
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
          <DialogTitle>Nova glosa manual</DialogTitle>
          <DialogDescription>
            Para o que a pré-auditoria não apontou. O valor é limitado ao saldo do item ou da conta.
          </DialogDescription>
        </DialogHeader>
        <form
          noValidate
          className="flex flex-col gap-4"
          onSubmit={(event) => {
            event.preventDefault()
            submit()
          }}
        >
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="glosa-item">Item</FieldLabel>
              <Select value={itemId} onValueChange={setItemId}>
                <SelectTrigger id="glosa-item">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    <SelectItem value={WHOLE_ACCOUNT}>Conta inteira</SelectItem>
                    {account.items.map((item) => (
                      <SelectItem key={item.id} value={item.id}>
                        {item.seq} · {item.code} · {item.description} ({formatMoney(item.total)})
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </Field>
            <Field data-invalid={show('amount') ? true : undefined}>
              <FieldLabel htmlFor="glosa-amount">Valor (R$)</FieldLabel>
              <Input
                id="glosa-amount"
                inputMode="decimal"
                placeholder="0,00"
                value={amountText}
                onChange={(e) => {
                  setAmountText(e.target.value)
                }}
                aria-invalid={show('amount') ? true : undefined}
              />
              {show('amount') && <FieldError>{show('amount')}</FieldError>}
            </Field>
            <Field data-invalid={show('glosaType') ? true : undefined}>
              <FieldLabel htmlFor="glosa-type">Tipo</FieldLabel>
              <Select
                value={glosaType}
                onValueChange={(value) => {
                  setGlosaType(value as GlosaType)
                }}
              >
                <SelectTrigger id="glosa-type" aria-invalid={show('glosaType') ? true : undefined}>
                  <SelectValue placeholder="Escolha" />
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
              {show('glosaType') && <FieldError>{show('glosaType')}</FieldError>}
            </Field>
            <Field data-invalid={show('reason') ? true : undefined}>
              <FieldLabel htmlFor="glosa-reason">Motivo</FieldLabel>
              <Textarea
                id="glosa-reason"
                rows={4}
                maxLength={MAX_NOTE_LENGTH}
                value={reason}
                onChange={(e) => {
                  setReason(e.target.value)
                }}
                aria-invalid={show('reason') ? true : undefined}
              />
              <FieldDescription>
                O hospital recebe este motivo na notificação da glosa.
              </FieldDescription>
              {show('reason') && <FieldError>{show('reason')}</FieldError>}
            </Field>
          </FieldGroup>
          {create.isError && <ErrorAlert error={create.error} title="A glosa não foi criada" />}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={create.isPending}>
              {create.isPending && <Spinner data-icon="inline-start" />}
              Criar glosa
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
