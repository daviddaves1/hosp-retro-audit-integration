import { useState } from 'react'
import { toast } from 'sonner'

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
import { Spinner } from '@/components/ui/spinner'

import { useSetBaseline } from './api'
import type { ComparisonRow } from './types'
import { normalizeDecimal } from './schemaForm'

const UNIT: Record<string, string> = {
  glosa_rate_pct: '%',
  avg_days_closing_to_payment: 'dias',
  avg_days_closing_to_finalized: 'dias',
}

/** Linha de base do processo manual (RF21): valor, unidade e de onde veio o número. */
export function BaselineDialog({ row, onClose }: { row: ComparisonRow; onClose: () => void }) {
  const save = useSetBaseline()
  const [value, setValue] = useState(
    row.baseline === null ? '' : String(row.baseline).replace('.', ','),
  )
  const [source, setSource] = useState(row.baseline_source ?? '')
  const [submitted, setSubmitted] = useState(false)
  const normalized = normalizeDecimal(value.trim())
  const errors = {
    value: /^\d+(\.\d+)?$/.test(normalized) ? null : 'Informe um número maior ou igual a zero.',
    source: source.trim().length < 3 ? 'Diga de onde veio o número (ex.: planilha 2025).' : null,
  }

  const submit = () => {
    setSubmitted(true)
    if (errors.value || errors.source) return
    save.mutate(
      {
        metric: row.metric,
        body: { value: normalized, unit: UNIT[row.metric] ?? 'un', source: source.trim() },
      },
      {
        onSuccess: () => {
          toast.success('Linha de base registrada.')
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
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Linha de base</DialogTitle>
          <DialogDescription>{row.label}</DialogDescription>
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
            <Field data-invalid={submitted && errors.value ? true : undefined}>
              <FieldLabel htmlFor="baseline-value">Valor ({UNIT[row.metric] ?? 'un'})</FieldLabel>
              <Input
                id="baseline-value"
                inputMode="decimal"
                value={value}
                onChange={(e) => {
                  setValue(e.target.value)
                }}
                aria-invalid={submitted && errors.value ? true : undefined}
              />
              {submitted && errors.value && <FieldError>{errors.value}</FieldError>}
            </Field>
            <Field data-invalid={submitted && errors.source ? true : undefined}>
              <FieldLabel htmlFor="baseline-source">Fonte</FieldLabel>
              <Input
                id="baseline-source"
                maxLength={200}
                value={source}
                onChange={(e) => {
                  setSource(e.target.value)
                }}
                aria-invalid={submitted && errors.source ? true : undefined}
              />
              <FieldDescription>
                O número do processo manual antes do HospAudit, com a origem para conferência.
              </FieldDescription>
              {submitted && errors.source && <FieldError>{errors.source}</FieldError>}
            </Field>
          </FieldGroup>
          {save.isError && <ErrorAlert error={save.error} title="A linha de base não foi salva" />}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending && <Spinner data-icon="inline-start" />}
              Salvar
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
