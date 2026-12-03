import { PaperclipIcon, XIcon } from 'lucide-react'
import { useRef, useState } from 'react'
import { toast } from 'sonner'

import type { Glosa } from '@/api/types'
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

import { useContestGlosa } from './api'
import {
  ACCEPTED_FILES,
  fileErrors,
  formatBytes,
  MAX_ARGUMENT,
  MAX_FILE_BYTES,
  MAX_FILES,
  MIN_ARGUMENT,
} from './rules'

/** Contestação da glosa (RF15): argumento e até 5 anexos de suporte (PDF, PNG ou JPEG). */
export function ContestDialog({ glosa, onClose }: { glosa: Glosa; onClose: () => void }) {
  const contest = useContestGlosa()
  const input = useRef<HTMLInputElement>(null)
  const [argument, setArgument] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [submitted, setSubmitted] = useState(false)
  const trimmed = argument.trim()
  const argumentError =
    trimmed.length < MIN_ARGUMENT
      ? `Explique a contestação com pelo menos ${MIN_ARGUMENT} caracteres.`
      : null
  const filesError = fileErrors(files)

  const addFiles = (list: FileList | null) => {
    if (!list) return
    const added = Array.from(list)
    setFiles((current) => [
      ...current,
      ...added.filter((f) => !current.some((c) => c.name === f.name && c.size === f.size)),
    ])
    if (input.current) input.current.value = '' // permite escolher o mesmo arquivo de novo
  }

  const submit = () => {
    setSubmitted(true)
    if (argumentError || filesError.length > 0) return
    contest.mutate(
      { glosaId: glosa.id, argument: trimmed, files },
      {
        onSuccess: () => {
          toast.success(`Glosa de ${formatMoney(glosa.amount)} contestada.`)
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
          <DialogTitle>Contestar a glosa de {formatMoney(glosa.amount)}</DialogTitle>
          <DialogDescription>
            O auditor da operadora analisa o argumento e os anexos e responde mantendo ou revertendo
            a glosa.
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
          <Field data-invalid={submitted && argumentError ? true : undefined}>
            <FieldLabel htmlFor="contest-argument">Argumento</FieldLabel>
            <Textarea
              id="contest-argument"
              rows={6}
              maxLength={MAX_ARGUMENT}
              value={argument}
              onChange={(e) => {
                setArgument(e.target.value)
              }}
              aria-invalid={submitted && argumentError ? true : undefined}
            />
            <FieldDescription>
              Por que a glosa não procede: justificativa clínica, autorização, contrato.{' '}
              {trimmed.length}/{MAX_ARGUMENT}
            </FieldDescription>
            {submitted && argumentError && <FieldError>{argumentError}</FieldError>}
          </Field>

          <Field data-invalid={filesError.length > 0 ? true : undefined}>
            <FieldLabel htmlFor="contest-files">Anexos</FieldLabel>
            <input
              ref={input}
              id="contest-files"
              type="file"
              multiple
              accept={ACCEPTED_FILES}
              className="sr-only"
              onChange={(e) => {
                addFiles(e.target.files)
              }}
            />
            <Button
              type="button"
              variant="outline"
              className="self-start"
              disabled={files.length >= MAX_FILES}
              onClick={() => input.current?.click()}
            >
              <PaperclipIcon data-icon="inline-start" />
              Escolher arquivos
            </Button>
            <FieldDescription>
              Opcional. Até {MAX_FILES} arquivos PDF, PNG ou JPEG, com até{' '}
              {MAX_FILE_BYTES / (1024 * 1024)} MB cada.
            </FieldDescription>
            {files.length > 0 && (
              <ul className="flex flex-col gap-1 text-sm" aria-label="Anexos escolhidos">
                {files.map((file) => (
                  <li
                    key={`${file.name}-${String(file.size)}`}
                    className="flex items-center justify-between gap-2 rounded-md border px-2 py-1"
                  >
                    <span className="truncate">{file.name}</span>
                    <span className="flex shrink-0 items-center gap-1 text-muted-foreground">
                      {formatBytes(file.size)}
                      <Button
                        type="button"
                        size="icon-sm"
                        variant="ghost"
                        aria-label={`Remover ${file.name}`}
                        onClick={() => {
                          setFiles((current) => current.filter((f) => f !== file))
                        }}
                      >
                        <XIcon />
                      </Button>
                    </span>
                  </li>
                ))}
              </ul>
            )}
            {filesError.map((message) => (
              <FieldError key={message}>{message}</FieldError>
            ))}
          </Field>

          {contest.isError && (
            <ErrorAlert error={contest.error} title="A contestação não foi registrada" />
          )}
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>
              Cancelar
            </Button>
            <Button type="submit" disabled={contest.isPending}>
              {contest.isPending && <Spinner data-icon="inline-start" />}
              Enviar contestação
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
